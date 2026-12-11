from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from mm_assist.config import ROOT


ITEM_LIST_ROI = (0.56, 0.26, 0.40, 0.74)


MAX_SCROLL_STEPS = 8


GATHER_SKILL_IDS = (
    "woodcut",
    "mine",
    "herb",
    "shear",
    "harvest",
    "hoe",
    "insect",
    "fish",
    "daily",
)


def compact_zh(text: str) -> str:
    return str(text or "").replace(" ", "").replace("　", "").strip()


_ZH_FOLD = str.maketrans(
    {
        "净": "淨",
        "凈": "淨",
        "铁": "鐵",
        "锭": "錠",
        "壮": "壯",
        "网": "網",
        "矿": "礦",
        "药": "藥",
        "采": "採",
        "胄": "冑",
        "铜": "銅",
        "脉": "脈",
        "树": "樹",
    }
)


def fold_zh(text: str) -> str:
    """繁简/OCR 近形折成同一串，便于全名比对。"""
    return compact_zh(text).translate(_ZH_FOLD)


def items_for_skill(skill_id: str, *, root: Path | None = None, memory_view=None) -> tuple[str, ...]:
    sid = str(skill_id or "").strip()
    if memory_view is not None:
        rows=memory_view.get('models')
        if (memory_view.get('profile')!='skill' or memory_view.get('skill_id')!=sid
                or not isinstance(rows,(list,tuple)) or not 0<len(rows)<=256
                or any(not isinstance(name,str) or not name.strip() or name!=name.strip() or len(name)>150 for name in rows)
                or len(set(rows))!=len(rows)):
            return ()
        return tuple(rows)
    return tuple(
        row["name"]
        for row in iter_tier_items(root=root)
        if row["skill_id"] == sid
    )


def item_list_row_positions(frame, skill_id: str, *, root: Path | None = None, memory_view=None) -> dict[str, int]:
    if memory_view is not None:
        rows={name:locate_skill_item(frame,skill_id=skill_id,name=name,root=root,memory_view=memory_view)
              for name in items_for_skill(skill_id,root=root,memory_view=memory_view)}
        return {name:hit['click_client'][1] for name,hit in rows.items() if hit.get('ok')}
    return {}


def locate_skill_item(
    frame: np.ndarray,
    *,
    skill_id: str,
    name: str,
    root: Path | None = None,
    memory_view: dict | None = None,
) -> dict[str, Any]:
    sid = str(skill_id or "").strip()
    item = str(name or "").strip()
    if frame is None or getattr(frame, "size", 0) == 0:
        return {"ok": False, "error": "empty_frame"}
    if not sid or not item:
        return {"ok": False, "error": "missing_name"}
    if memory_view is not None:
        if memory_view.get('profile')!='skill' or memory_view.get('skill_id')!=sid:
            return {'ok':False,'error':'invalid_memory_view'}
        from mm_assist.perception.process_sense import _memory_facility_button
        buttons=memory_view.get('buttons',{});matches=[label for label in buttons if fold_zh(label)==fold_zh(item)]
        if len(matches)>1:return {'ok':False,'error':'ambiguous_native_row'}
        if matches:
            return {**_memory_facility_button(frame,memory_view,matches[0],''),'name':item,'skill_id':sid}
        visible=[name for name in items_for_skill(sid,root=root,memory_view=memory_view)
                 if any(fold_zh(name)==fold_zh(label) for label in buttons)]
        plan=(scroll_plan_for_item(sid,item,visible,root=root,memory_view=memory_view)
              if visible and any(fold_zh(item)==fold_zh(name) for name in memory_view.get('models',())) else {})
        if plan:plan={**plan,'src':'memory','visible_names':visible}
        return {'ok':False,'error':'native_row_not_visible','name':item,'skill_id':sid,
                'scroll_plan':plan,'src':'memory'}
    return {'ok':False,'src':'memory','error':'memory_unavailable','name':item,'skill_id':sid}


def scroll_plan_for_item(
    skill_id: str,
    name: str,
    visible_names: list[str] | tuple[str, ...],
    *,
    root: Path | None = None,
    memory_view=None,
) -> dict[str, Any]:
    """目标不在可见集时给出向下滚动计划（禁止向上）。"""
    sid = str(skill_id or "").strip()
    target = str(name or "").strip()
    catalog = items_for_skill(sid, root=root, memory_view=memory_view)
    if target not in catalog:
        matches=[entry for entry in catalog if fold_zh(entry)==fold_zh(target)]
        if len(matches)!=1:return {"needs_scroll": 0, "direction": None, "error": "unknown_item"}
        target=matches[0]
    if target in visible_names:
        return {"needs_scroll": 0, "direction": None}
    if not visible_names:
        idx = catalog.index(target)
        viewport = 4
        steps = max(0, idx - viewport + 1)
        return {
            "needs_scroll": min(steps, MAX_SCROLL_STEPS),
            "direction": "down" if steps > 0 else None,
            "hint": "no_visible_anchor",
        }
    visible_idx = [catalog.index(v) for v in visible_names if v in catalog]
    if not visible_idx:
        return {"needs_scroll": 1, "direction": "down", "hint": "no_catalog_anchor"}
    target_idx = catalog.index(target)
    max_vis = max(visible_idx)
    if target_idx > max_vis:
        steps = target_idx - max_vis
        return {
            "needs_scroll": min(steps, MAX_SCROLL_STEPS),
            "direction": "down",
        }
    return {
        "needs_scroll": 0,
        "direction": None,
        "error": "scroll_up_forbidden",
        "hint": "target_above_viewport",
    }


def item_list_scroll_drag_points(
    frame: np.ndarray, *, step: int = 0, memory_view=None
) -> tuple[tuple[int, int], tuple[int, int]]:
    """按原生列表可视区域或登记配置生成向下拖动。"""
    h, w = int(frame.shape[0]), int(frame.shape[1])
    if memory_view is not None:
        import math
        try:
            x,y,width,height=memory_view['viewport']
            sw,sh=memory_view['screen_size']
            if (memory_view.get('profile')!='skill'
                    or not all(type(v) in (float,int) and math.isfinite(v) for v in (x,y,width,height,sw,sh))
                    or not 100<=min(w,h)<=max(w,h)<=16384
                    or not 100<=min(sw,sh)<=max(sw,sh)<=16384 or abs((w/h)/(sw/sh)-1)>.01
                    or min(x,y)<0 or min(width,height)<40 or x+width>sw+1 or y+height>sh+1):
                raise ValueError('native skill viewport bounds')
            x,y,width,height=x*w/sw,y*h/sh,width*w/sw,height*h/sh
        except (KeyError,TypeError):
            raise ValueError('native skill viewport unavailable') from None
        return (round(x+width/2),round(y+height*.8)),(round(x+width/2),round(y+height*.2))
    spec = json.loads((ROOT / 'knowledge/ui/config/process_navigation.json').read_text(encoding='utf-8'))['gather_list_down']
    x, y0f = float(spec['x']), float(spec['start_y'])
    y1f = float(spec['second_end_y'] if int(step) >= 1 else spec['end_y'])
    rx, ry, rw, rh = ITEM_LIST_ROI
    if not (rx < x < rx + rw and ry < y1f < y0f < ry + rh):
        raise ValueError('invalid gather list drag coordinates')
    return (int(w * x), int(h * y0f)), (int(w * x), int(h * y1f))


def locate_find_nearby(
    frame: np.ndarray,
    *,
    root: Path | None = None,
    allow_ocr: bool = True,
    memory_view: dict | None = None,
) -> dict[str, Any]:
    if memory_view is not None:
        if memory_view.get('profile')!='skill_detail':return {'ok':False,'error':'invalid_memory_view'}
        from mm_assist.perception.process_sense import _memory_facility_button
        from mm_assist.memory.readers.living_skill_ui import SKILL_DETAIL_ACTIONS
        caption=SKILL_DETAIL_ACTIONS.get(memory_view.get('skill_id'),'尋找附近位置')
        return _memory_facility_button(frame,memory_view,caption,'')
    return {'ok':False,'src':'memory','error':'memory_unavailable'}


def iter_tier_items(*, root: Path | None = None) -> list[dict[str, str]]:
    """living_skill_gather_tiers 中全部详情物清单。"""
    import json

    tiers_path = (root or ROOT) / "knowledge" / "ui" / "config" / "living_skill_gather_tiers.json"
    if not tiers_path.is_file():
        return []
    data = json.loads(tiers_path.read_text(encoding="utf-8"))
    out: list[dict[str, str]] = []
    for skill in data.get("skills") or []:
        if not isinstance(skill, dict):
            continue
        sid = str(skill.get("id") or "").strip()
        for tier in skill.get("tiers") or []:
            if not isinstance(tier, dict):
                continue
            for item in tier.get("items") or []:
                if not isinstance(item, dict):
                    continue
                name = str(item.get("name") or "").strip()
                if sid and name:
                    out.append({"skill_id": sid, "name": name})
    return out


def default_gather_item_name(skill_id: str, *, root: Path | None = None) -> str:
    """该 skill 在 tiers 配置中的第一个入门详情物。"""
    sid = str(skill_id or "").strip()
    for row in iter_tier_items(root=root):
        if row["skill_id"] == sid:
            return row["name"]
    raise ValueError(f"no default item for skill={sid!r}")
