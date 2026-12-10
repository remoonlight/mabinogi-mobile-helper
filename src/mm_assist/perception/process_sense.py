from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from mm_assist.config import ROOT
from mm_assist.life_plan.types import FACILITY_ORDER
from mm_assist.perception.item_sense import compact_zh


HUB_CARD_IDS = ("metal", "wood", "leather", "cloth", "medicine", "food")

RECIPE_FACILITIES = FACILITY_ORDER

FACILITY_LIST_ROI = (0.38, 0.06, 0.60, 0.78)

FACILITY_TITLES: dict[str, tuple[str, ...]] = {
    "metal": ("金屬加工", "金属加工", "屬加工", "属加工"),
    "wood": ("木材加工",),
    "leather": ("皮革加工",),
    "cloth": ("布料加工",),
    "medicine": ("藥品加工", "药品加工", "品加工"),
    "food": ("食材加工",),
}

PROCESS_BTN_NEEDLES = ("前往加工", "加工")

_CATALOG_CACHE: dict[str, dict[str, Any]] = {}


def _root(root: Path | None) -> Path:
    return Path(root) if root is not None else ROOT


def catalog_path(*, root: Path | None = None) -> Path:
    return _root(root) / "knowledge" / "templates" / "process" / "catalog.json"


def load_catalog(*, root: Path | None = None) -> dict[str, Any]:
    path = catalog_path(root=root)
    key = str(path.resolve()) if path.exists() else str(path)
    cached = _CATALOG_CACHE.get(key)
    if cached is not None:
        return cached
    if not path.is_file():
        data: dict[str, Any] = {"schema": "process_sense_catalog_v1", "facilities": {}, "material_reuse": {}}
        _CATALOG_CACHE[key] = data
        return data
    data = json.loads(path.read_text(encoding="utf-8"))
    _CATALOG_CACHE[key] = data
    return data


def recipes_for_facility(facility: str, *, root: Path | None = None) -> tuple[dict[str, Any], ...]:
    fid = str(facility or "").strip()
    cat = load_catalog(root=root)
    rows = (cat.get("facilities") or {}).get(fid) or []
    if isinstance(rows, dict):
        rows = rows.get("recipes") or []
    rows=[dict(r) for r in rows if isinstance(r,dict)]
    if _root(root)==ROOT:
        from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS, FOOD_PROCESSING
        native=CRYSTAL_VARIANTS if fid=='medicine' else FOOD_PROCESSING if fid=='food' else ()
        rows.extend({'id':'native_'+name,'name':name,'label':name,
                     'list_label':f'{name}({native[name]})' if fid=='medicine' else name,'native_only':True}
                    for name in native if not any(row.get('name')==name for row in rows))
    return tuple(rows)


def _find_recipe(
    facility: str,
    name: str,
    *,
    variant: str | None = None,
    root: Path | None = None,
) -> dict[str, Any] | None:
    want = compact_zh(name)
    var = compact_zh(variant or "")
    hits = [
        row
        for row in recipes_for_facility(facility, root=root)
        if compact_zh(str(row.get("name") or row.get("label") or "")) == want
    ]
    if not hits:
        return None
    if var:
        for row in hits:
            if compact_zh(str(row.get("variant") or "")) == var:
                return row
        return None
    if len(hits) == 1:
        return hits[0]
    unmarked = [row for row in hits if not compact_zh(str(row.get("variant") or ""))]
    return unmarked[0] if len(unmarked) == 1 else None


def _empty_frame(frame: np.ndarray | None) -> bool:
    return frame is None or getattr(frame, "size", 0) == 0


def _is_half_window(frame: np.ndarray) -> bool:
    h, w = int(frame.shape[0]), int(frame.shape[1])
    if w < 200 or h < 200:
        return True
    return (w / max(h, 1)) < 0.35


def locate_hub_card(
    frame: np.ndarray,
    card_id: str,
    *,
    root: Path | None = None,
    memory_view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cid = str(card_id or "").strip()
    if _empty_frame(frame):
        return {"ok": False, "found": False, "card_id": cid, "error": "empty_frame"}
    if cid not in HUB_CARD_IDS:
        return {"ok": False, "found": False, "card_id": cid, "error": "unknown_card"}
    if memory_view is not None:
        if memory_view.get('profile')!='hub':
            return {'ok':False,'found':False,'src':'memory','error':'wrong_page'}
        return _memory_facility_button(frame,memory_view,FACILITY_TITLES[cid][0],'')

    return {'ok':False,'found':False,'src':'memory','error':'memory_unavailable'}


def recipe_detail_matches(memory_view, facility, recipe, label):
    if memory_view.get('profile')!='recipe' or memory_view.get('facility')!=facility:
        return False
    texts=memory_view.get('texts',())
    if label in texts:
        return True
    from mm_assist.life_plan.recipes import RECIPES
    spec=RECIPES.get(recipe)
    return bool(spec and spec.facility==facility and recipe in texts
                and memory_view.get('materials')==spec.inputs)


def locate_process_button(
    frame: np.ndarray,
    *,
    root: Path | None = None,
    prefer_ocr: bool = False,
    memory_view: dict[str, Any] | None = None,
    facility: str = '',
    recipe: str = '',
) -> dict[str, Any]:
    native_recipe=_find_recipe(facility,recipe,variant=recipe_click_variant(recipe),root=root) if recipe else None
    if native_recipe and native_recipe.get('native_only') and memory_view is None:
        return {'ok':False,'found':False,'src':'memory','error':'native_recipe_required'}
    if memory_view is not None:
        labels=[name for name in PROCESS_BTN_NEEDLES if name in memory_view.get('buttons',{})]
        if memory_view.get('profile')!='recipe' or len(labels)!=1:
            return {'ok':False,'found':False,'src':'memory','error':'not_recipe'}
        row=native_recipe
        if recipe and (not row or not recipe_detail_matches(memory_view,facility,recipe,row.get('label',recipe))):
            return {'ok':False,'found':False,'src':'memory','error':'wrong_recipe'}
        if row and row.get('native_only'):
            from mm_assist.life_plan.recipes import RECIPES
            if memory_view.get('materials')!=RECIPES[recipe].inputs:
                return {'ok':False,'found':False,'src':'memory','error':'wrong_recipe_materials'}
        label=labels[0]
        hit=_memory_facility_button(frame,memory_view,label,facility)
        return {**hit,'label':label,'at_facility':label=='加工','materials_ok':bool(hit['ok']),
                'recipe':recipe,'variant_id':'memory_here' if label=='加工' else 'memory_away'}
    return {'ok':False,'found':False,'src':'memory','error':'memory_unavailable'}


def _memory_facility_button(frame, memory_view, kind, facility, *, client_size=None):
    if memory_view is None:
        return None
    base = {'ok': False, 'found': False, 'name': {'claim_all':'全部領取','go_equip':'前往設備'}.get(kind,kind), 'src': 'memory'}
    try:
        if client_size is None:
            if _empty_frame(frame):return {**base,'error':'empty_frame'}
            sh,sw=frame.shape[:2]
        else:
            sw,sh=client_size
            if any(type(v) is not int or not 100<=v<=16384 for v in (sw,sh)):
                return {**base,'error':'client_mismatch'}
        if facility and memory_view['facility'] != facility:
            return {**base, 'error': 'wrong_facility'}
        button = memory_view.get('named_buttons',memory_view['buttons'])[kind] if kind not in ('claim_all','go_equip') else memory_view['buttons'][kind]
        if not button['present'] or not button['usable']:
            return {**base, 'error': 'not_available'}
        vw, vh = memory_view['screen_size']
        if min(vw, vh) <= 0 or abs((sw/sh)/(vw/vh)-1) > 0.01:
            return {**base, 'error': 'client_mismatch'}
        x, y, w, h = button['rect']
        x, y, w, h = x*sw/vw, y*sh/vh, w*sw/vw, h*sh/vh
        if min(w,h) < 4 or min(x,y) < 0 or x+w > sw+1 or y+h > sh+1:
            return {**base, 'error': 'invalid_rect'}
        return {**base, 'ok': True, 'found': True, 'peak': 1.0,
                'bbox': {'x': round(x), 'y': round(y), 'w': round(w), 'h': round(h)},
                'click_client': [round(x+w/2), round(y+h/2)], 'facility': memory_view.get('facility','')}
    except (KeyError,TypeError,ValueError,ZeroDivisionError):
        return {**base, 'error': 'invalid_memory_view'}


def locate_claim_all(frame, *, root=None, prefer_ocr=False, memory_view=None, facility=''):
    return _memory_facility_button(frame,memory_view,'claim_all',facility) or {'ok':False,'found':False,'src':'memory','error':'memory_unavailable'}


def locate_go_equip(frame, *, root=None, memory_view=None, facility=''):
    return _memory_facility_button(frame,memory_view,'go_equip',facility) or {'ok':False,'found':False,'src':'memory','error':'memory_unavailable'}


def locate_result_confirm(frame, *, root=None, memory_view=None):
    if not memory_view or memory_view.get('profile') not in {'result','result_hud'}:
        return {'ok':False,'src':'memory','error':'wrong_page'}
    return _memory_facility_button(frame,memory_view,'確認','')


def locate_common_popup_confirm(frame, *, root=None, memory_view=None):
    if (not memory_view or memory_view.get('profile')!='common_popup' or memory_view.get('present') is not True
            or memory_view.get('buttons',{}).get('確認',{}).get('is_cancel') is not False):
        return {'ok':False,'src':'memory','error':'wrong_popup'}
    return _memory_facility_button(frame,memory_view,'確認','')


def detect_facility_page(
    frame: np.ndarray,
    *,
    expected: str | None = None,
    root: Path | None = None,
    memory_view: dict[str, Any] | None = None,
    client_size: tuple[int, int] | None = None,
) -> dict[str, Any]:
    if _empty_frame(frame):
        if memory_view is None or client_size is None:
            return {"ok": False, "error": "empty_frame"}
        try:
            sw, sh = client_size
            if (any(type(v) is not int or not 200 <= v <= 16384 for v in (sw, sh))
                    or sw / sh < 0.35):
                return {"ok": False, "error": "half_window"}
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid_client_size"}
    elif _is_half_window(frame):
        return {"ok": False, "error": "half_window"}
    else:
        sh, sw = frame.shape[:2]

    if memory_view is not None:
        try:
            fid = memory_view['facility']
            identity = memory_view['identity']
            vw, vh = memory_view['screen_size']
            if (memory_view.get('error') or fid not in FACILITY_TITLES
                    or len(identity) != 5 or any(type(v) is not int or v <= 0 for v in identity)
                    or memory_view['window'] != identity[4]
                    or list(memory_view['view_root']) != list(identity[2:4])
                    or any(not math.isfinite(v) or not 100 <= v <= 16384 for v in (vw,vh))
                    or abs((sw/sh)/(vw/vh)-1) > 0.01):
                return {'ok': False, 'error': 'invalid_memory_view', 'src': 'memory'}
            if expected and fid != expected:
                return {'ok': False, 'error': 'wrong_facility', 'facility': fid, 'expected': expected, 'src': 'memory'}
            return {'ok': True, 'facility': fid, 'src': 'memory'}
        except (KeyError,TypeError,ValueError,ZeroDivisionError):
            return {'ok': False, 'error': 'invalid_memory_view', 'src': 'memory'}

    return {'ok':False,'src':'memory','error':'memory_unavailable'}


def _iron_need_variant(name: str, variant: str | None) -> bool:
    return compact_zh(name) == "鐵錠" and not compact_zh(variant or "")


def recipe_click_variant(name: str) -> str | None:
    """投料点配方：鐵錠必须消歧到鐵礦石档。"""
    if compact_zh(name) == "鐵錠":
        return "iron_ore"
    return None


def locate_process_recipe(
    frame: np.ndarray,
    *,
    facility: str,
    name: str,
    variant: str | None = None,
    root: Path | None = None,
    prefer_ocr: bool = False,
    memory_view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    fid = str(facility or "").strip()
    item = str(name or "").strip()
    var = str(variant).strip() if variant else None
    base = {
        "src": "memory",
        "facility": fid,
        "name": item,
        "variant": var,
        "found": False,
        "ok": False,
    }
    if _empty_frame(frame):
        return {**base, "error": "empty_frame"}
    if fid not in RECIPE_FACILITIES:
        return {**base, "error": "unsupported_facility"}
    if not item:
        return {**base, "error": "missing_name"}
    if _iron_need_variant(item, var):
        return {**base, "error": "need_variant"}
    native_recipe=_find_recipe(fid,item,variant=var,root=root)
    if native_recipe and native_recipe.get('native_only') and memory_view is None:
        return {**base,'src':'memory','error':'native_recipe_required'}

    if memory_view is not None and memory_view.get('profile')=='recipe':
        return {**base,'src':'memory','error':'recipe_open'}

    page = detect_facility_page(frame, expected=fid, root=root,
        **({'memory_view': memory_view} if memory_view is not None else {}))
    if not page.get("ok"):
        return {**base, "error": page.get("error") or "unknown_page", "page": page}

    row = native_recipe
    if row is None:
        return {**base, "error": "unknown_recipe"}
    if memory_view is not None and 'named_buttons' in memory_view:
        label=str(row.get('list_label') or row.get('label') or item)
        hit=_memory_facility_button(frame,memory_view,label,fid)
        if hit.get('error')=='invalid_memory_view' and label not in memory_view['named_buttons']:
            hit={**hit,'error':'not_found'}
        scroll=memory_view.get('recipe_scrolls',{}).get(label)
        if scroll:
            scroll={**scroll,'identity':memory_view['identity'],'screen_size':memory_view['screen_size']}
            x,y,w,h=scroll['position'];vx,vy,vw,vh=scroll['viewport']
            scroll['direction']='up' if y<vy else 'down' if y+h>vy+vh else 'visible'
            hit={**hit,'scroll':scroll}
        return {**base,**hit,'name':item}
    return {**base,'src':'memory','error':'native_recipe_required'}
