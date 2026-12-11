
from __future__ import annotations

from mm_assist.memory.readers.ui_stack import native_sample_age_valid

import contextvars
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

from mm_assist.config import ROOT

log = logging.getLogger(__name__)

_inspect_stack_key: contextvars.ContextVar[str] = contextvars.ContextVar(
    "inspect_stack_key", default=""
)


def _inspect_cost(t0: float) -> dict[str, Any]:
    return {
        "tpl_n": 0,
        "ocr_n": 0,
        "ms": (time.perf_counter() - t0) * 1000.0,
    }


NODE_ZH: dict[str, str] = {
    'network_retry':'網路連線狀態不穩定',
    "main_hud": "主界面",
    "system_menu": "菜单",
    "profile": "角色",
    "profile:info": "角色-我的资讯",
    "profile:combat": "角色-战斗技能",
    "profile:career": "角色-职业",
    "life_grid": "角色-生活技能",
    "gather_skill": "角色-生活技能-技能列表",
    "gather_detail": "角色-生活技能-技能详情",
    "craft_shell": "制作",
    "craft_items": "制作-道具",
    "craft_item_recipe": "制作-道具-配方",
    "craft_quick": "制作-快速制作",
    "craft_hub": "制作-加工",
    "craft_make": "制作-制作",
    "craft_alchemy": "制作-炼金术",
    "facility": "制作-加工-设施",
    "facility_recipe": "制作-加工-加工详情",
    "facility_detail": "制作-加工-加工详情",
    "inventory": "背包",
        "map_dunbarton": "地图-杜巴顿",
    "map_continent": "地图-欧拉大陆",
    "map_kuhan": "地图-库汉",
    "map": "地图",
    "currency_wallet": "持有的货币",
    "dialog": "对话",
    "dialog_skip": "对话-跳过对话",
    "item_info": "物品详情",
    "obtain_method": "获得方法",
    "overlay": "离开主界面",
}

_SKIP_ZH = frozenset({"map_dunbarton_nerys", "unknown"})
_UNKNOWN_ZH = "未知界面"

# 生活技能大格：九门采集（与 knowledge/templates/life_grid 对齐）
LIFE_GRID_GATHER: tuple[tuple[str, str], ...] = (
    ("日常採集", "daily"),
    ("伐木", "woodcut"),
    ("採礦", "mine"),
    ("採集藥草", "herb"),
    ("剪羊毛", "shear"),
    ("收割", "harvest"),
    ("鋤地", "hoe"),
    ("昆蟲採集", "insect"),
    ("釣魚", "fish"),
)


def _gather_skill_sid(node: str) -> str:
    key = str(node or "").strip()
    if key.startswith("gather_skill:"):
        return key.split(":", 1)[1].strip()
    return ""


def _facility_fid(node: str) -> str:
    fid, _rec = _facility_parts(node)
    return fid


FACILITY_ZH: dict[str, str] = {
    "metal": "金属加工",
    "wood": "木材加工",
    "leather": "皮革加工",
    "cloth": "布料加工",
    "medicine": "药品加工",
    "food": "食材加工",
}


_RECIPE_DISP = str.maketrans("鐵錠礦藥級淨樹", "铁锭矿药级净树")


def _facility_parts(node: str) -> tuple[str, str]:
    key = str(node or "").strip()
    if not key.startswith("facility:"):
        return ("", "")
    rest = key.split(":", 1)[1].strip()
    if not rest:
        return ("", "")
    if ":" in rest:
        fid, rec = rest.split(":", 1)
        return (fid.strip(), rec.strip())
    return (rest, "")


def _recipe_zh(label: str) -> str:
    from mm_assist.perception.item_sense import fold_zh

    return fold_zh(label).translate(_RECIPE_DISP)


def _is_coal_vein_spot(spot: str) -> bool:
    from mm_assist.perception.item_sense import fold_zh

    blob = fold_zh(spot)
    return bool(blob) and fold_zh("礦脈") in blob


def _is_woodcut_spot(spot: str) -> bool:
    from mm_assist.perception.item_sense import fold_zh

    blob = fold_zh(spot)
    return blob == fold_zh("伐木")


def _stack_labels() -> dict[str, str]:
    from mm_assist.memory.readers.ui_stack import _cfg

    raw = _cfg().get("labels") or {}
    return {str(k): str(v) for k, v in raw.items() if str(v).strip()}


def format_node_zh(node: str, *, stp: int | None = None) -> str:
    key = str(node or "").strip()
    if not key:
        return "—"
    if key.startswith("stack:"):
        cls = key.split(":", 1)[1].strip()
        return _stack_labels().get(cls) or _UNKNOWN_ZH
    if key.startswith("fine:"):
        inner = key.split(":", 1)[1].strip()
        if inner == "craft_hub":
            return "—"
        if inner == "facility":
            return NODE_ZH["facility"]
        if inner == "facility_recipe":
            return NODE_ZH["facility_recipe"]
        if inner == "facility_detail":
            return NODE_ZH["facility_detail"]
        if inner == "life_grid":
            return NODE_ZH["life_grid"]
        return format_node_zh(inner)
    sid = _gather_skill_sid(key)
    if sid:
        label = {kid: lab for lab, kid in LIFE_GRID_GATHER}.get(sid, "")
        return f"角色-生活技能-{label}" if label else "角色-生活技能-技能列表"
    fid = _facility_fid(key)
    if fid:
        name = FACILITY_ZH.get(fid, "")
        base = f"制作-加工-{name}" if name else "制作-加工-设施"
        rec = _facility_parts(key)[1]
        if rec:
            return f"{base}-{_recipe_zh(rec)}"
        return base
    if key.startswith("item_info:"):
        tail = key.split(":", 1)[1].strip()
        return f"物品详情-{_recipe_zh(tail)}" if tail else "物品详情"
    if key.startswith("obtain_method:"):
        tail = key.split(":", 1)[1].strip()
        return f"获得方法-{_recipe_zh(tail)}" if tail else "获得方法"
    if key.startswith("gather_detail:"):
        tail = key.split(":", 1)[1].strip()
        base = NODE_ZH["gather_detail"]
        return f"{base}-{_recipe_zh(tail)}" if tail else base
    if key.startswith("map:"):
        tail = key.split(":", 1)[1].strip()
        return f"地图-{tail}" if tail else "地图"
    if key.startswith("profile:"):
        return NODE_ZH.get(key, NODE_ZH["profile"])
    if key in _SKIP_ZH or key not in NODE_ZH:
        return _UNKNOWN_ZH
    if key == "main_hud":
        if stp == 1:
            return "主界面-动作中"
        if stp == 0:
            return "主界面-待机"
        return NODE_ZH[key]
    return NODE_ZH[key]


def inspect_page_zh(node: str, *, stack_ready: bool, stp: int | None = None) -> str:
    """先栈、再 stp、再中文。栈未就绪不给页名。製作壳粗名不上栏。"""
    if not stack_ready:
        return "—"
    key = str(node or "").strip()
    if not key or key in ("craft_shell", "fine:craft_hub"):
        return "—"
    return format_node_zh(key, stp=stp if key == "main_hud" else None)


HUD_HOLD_SAMPLES = 2
CRAFT_WEAK_SAMPLES = 3


def is_main_hud_node(node: str) -> bool:
    return str(node or "").strip() == "main_hud"


def _profile_shell_fine(node: str) -> bool:
    n = str(node or "").strip()
    return n in ("life_grid", "gather_detail", "gather_skill") or n.startswith(
        ("profile:", "gather_detail:", "gather_skill:"))


def _life_grid_fine(node: str) -> bool:
    n = str(node or "").strip()
    return n == "gather_detail" or n.startswith(("gather_detail:", "gather_skill:"))


def _craft_shell_fine(node: str) -> bool:
    return str(node or "").strip() in _CRAFT_SHELL_NODES


def _item_info_fine(node: str) -> bool:
    n = str(node or "").strip()
    return n.startswith("item_info:") and bool(n.split(":", 1)[1].strip())


def _obtain_method_fine(node: str) -> bool:
    n = str(node or "").strip()
    return n.startswith("obtain_method:") and bool(n.split(":", 1)[1].strip())


def _gather_detail_fine(node: str) -> bool:
    n = str(node or "").strip()
    return n.startswith("gather_detail:") and bool(n.split(":", 1)[1].strip())


def _detail_mat(node: str) -> str:
    n = str(node or "").strip()
    for prefix in ("item_info:", "obtain_method:"):
        if n.startswith(prefix):
            return n.split(":", 1)[1].strip()
    return ""


def _craft_shell_coarse(node: str) -> bool:
    return str(node or "").strip() in ("craft_shell", "fine:craft_hub")


def _facility_page(node: str) -> bool:
    n = str(node or "").strip()
    return n in ("facility", "facility_recipe") or n.startswith("facility:")


def _keep_inspect_stack(prev: dict[str, Any], cur_d: dict[str, Any]) -> dict[str, Any]:
    kept = dict(prev or {})
    kept["stack_names"] = list(cur_d.get("stack_names") or kept.get("stack_names") or [])
    kept["stack_ready"] = bool(cur_d.get("stack_ready"))
    return kept


def hold_inspect_payload(
    prev: dict[str, Any] | None,
    cur: dict[str, Any],
    *,
    hud_streak: int = 0,
) -> tuple[dict[str, Any], int]:
    from mm_assist.memory.readers.ui_stack import craft_node_from_stack, stack_node

    cur_d = dict(cur or {})
    if any((prev or {}).get(key) for key in ("profile_mem", "map_mem", "craft_mem", "obtain_mem",'skill_mem','popup_mem')):

        if float(cur_d.get("stack_sampled_ts") or 0) < float(prev.get("stack_sampled_ts") or 0):
            return dict(prev), int(hud_streak or 0)
    prev_n = str((prev or {}).get("node") or "").strip()
    cur_n = str(cur_d.get("node") or "").strip()
    ready = bool(cur_d.get("stack_ready"))
    if cur_d.get("skew"):
        return dict(prev or {}), int(hud_streak or 0)
    if cur_d.get('native_pending'):
        return cur_d,0
    if ready and not cur_n:
        filled = stack_node(
            [str(x) for x in (cur_d.get("stack_names") or [])],
            ready=True,
        )
        if filled:
            cur_d["node"] = filled
            cur_n = filled
    if not prev_n:
        return cur_d, (1 if is_main_hud_node(cur_n) and ready else 0)
    if not ready:
        return dict(prev or {}), int(hud_streak or 0)
    if not cur_n:
        return dict(prev or {}), 0
    if cur_n == prev_n:
        return cur_d, (hud_streak + 1 if is_main_hud_node(cur_n) else 0)

    if cur_n == "profile" and (
        (_profile_shell_fine(prev_n) and not cur_d.get("profile_looked"))
        or _life_grid_fine(prev_n)
    ):
        kept = dict(prev or {})
        kept["stack_names"] = list(cur_d.get("stack_names") or kept.get("stack_names") or [])
        kept["stack_ready"] = ready
        return kept, 0

    if (
        (cur_n == "life_grid" and _life_grid_fine(prev_n) and not cur_d.get("life_looked"))
        or (cur_n == "item_info" and _item_info_fine(prev_n))
        or (cur_n == "obtain_method" and _obtain_method_fine(prev_n))
        or (cur_n == "gather_detail" and _gather_detail_fine(prev_n))
    ):
        return _keep_inspect_stack(dict(prev or {}), cur_d), 0

    mat = _detail_mat(prev_n)
    if (
        (cur_n == "obtain_method" and _item_info_fine(prev_n) and mat)
        or (cur_n == "item_info" and _obtain_method_fine(prev_n) and mat)
    ):
        out = dict(cur_d)
        out["node"] = f"{cur_n}:{mat}"
        return out, 0
    if _craft_shell_coarse(cur_n) and _craft_shell_fine(prev_n):
        kept = _keep_inspect_stack(dict(prev or {}), cur_d)
        return kept, 0
    if _craft_shell_fine(cur_n) and _craft_shell_fine(prev_n) and cur_n != prev_n:
        how = str(cur_d.get("craft_how") or "")
        if how == "tpl" or cur_d.get("craft_mem"):
            cur_d.pop("craft_weak", None)
            return cur_d, 0
        prev_weak = (prev or {}).get("craft_weak")
        same = (
            isinstance(prev_weak, (list, tuple))
            and len(prev_weak) >= 2
            and str(prev_weak[0]) == cur_n
        )
        n = int(prev_weak[1]) + 1 if same else 1
        if n >= CRAFT_WEAK_SAMPLES:
            cur_d.pop("craft_weak", None)
            return cur_d, 0
        kept = _keep_inspect_stack(dict(prev or {}), cur_d)
        kept["craft_weak"] = (cur_n, n)
        return kept, 0

    if _facility_page(prev_n) and cur_n in ("craft_hub", "craft_shell", "fine:craft_hub"):
        layer = craft_node_from_stack(
            [str(x) for x in (cur_d.get("stack_names") or [])]
        )
        if layer not in ("fine:facility", "fine:facility_recipe"):
            return cur_d, 0
        if not cur_d.get("hub_cards"):
            return _keep_inspect_stack(dict(prev or {}), cur_d), 0
    if is_main_hud_node(cur_n) and not list(cur_d.get("stack_names") or []):
        if not cur_d.get("hud_menu_icon"):
            try:
                stp_i = int(cur_d["stp"]) if cur_d.get("stp") is not None else None
            except (TypeError, ValueError):
                stp_i = None
            if stp_i not in (0, 1) and not cur_d.get("empty_ok"):
                frozen = dict(prev or {})
                frozen["held"] = True
                return frozen, int(hud_streak or 0)
    if is_main_hud_node(cur_n) and not is_main_hud_node(prev_n):
        streak = int(hud_streak) + 1
        if streak < HUD_HOLD_SAMPLES:
            frozen = dict(prev or {})
            frozen["held"] = True
            return frozen, streak
        return cur_d, 0
    return cur_d, 0


def mem_inspect_node(view: Any = None) -> str:
    """仅内存界面参数。menu=0 主界面；menu 族就是菜单。不扫画面。"""
    from mm_assist.life_execute.ui_logic import node_from_mem
    from mm_assist.perception.state_ui import read_state_ui

    v = view if view is not None else read_state_ui()
    if v is None:
        return ""
    node, _tab = node_from_mem(v)
    if node in NODE_ZH:
        return node
    return ""


_CRAFT_SHELL_NODES = frozenset({"craft_quick", "craft_hub", "craft_make", "craft_alchemy"})


def _edge_xy(
    frame: Any,
    eid: str,
    frm: str,
    to: str,
    *,
    skill_id: str = "",
    facility: str = "",
) -> tuple[int, int] | None:
    from mm_assist.life_execute.ui_nav import locate_edge

    return locate_edge(
        {"id": eid, "from": frm, "to": to},
        frame,
        skill_id=skill_id,
        facility=facility,
    )


_NATIVE_MARKER_PROFILES={
    'overlay':('quick_navigator','overlay'),
    'currency_wallet':('currency_wallet',),
    'inventory':('inventory',),
    'main_hud':('hud',),
    'system_menu':('menu',),'profile':('profile',),'life_grid':('profile',),
    'gather_skill':('skill',),'gather_detail':('skill_detail',),
    **dict.fromkeys((*_CRAFT_SHELL_NODES,'craft_shell'),('hub',)),
    'facility':(None,'recipe'),'facility_recipe':('recipe',),'facility_detail':('item_card',),
    'craft_items':('craft',),'craft_item_recipe':('craft_recipe',),
    'item_info':('item_card',),'obtain_method':('obtain',)}


def _native_spot(node,spot,frame,native,client_size=None):
    from mm_assist.perception.item_sense import fold_zh
    from mm_assist.perception.process_sense import _memory_facility_button
    group,_,detail=node.partition(':');profile=native.get('profile')
    if native.get('error') or native.get('diagnostic_only') or profile not in _NATIVE_MARKER_PROFILES.get(group,()):return None
    if group=='gather_skill' and detail and native.get('skill_id')!=detail:return None
    if group in {'gather_detail','item_info','obtain_method'} and detail and fold_zh(native.get('item_name',''))!=fold_zh(detail):return None
    fid=_facility_fid(node)
    if fid and native.get('facility')!=fid:return None
    label={'右上 X':'關閉','关闭/X':'關閉','关闭详情':'關閉','关闭背包':'關閉',
           '菜单':'選單',
           '生活技能 Tab':'生活技能','快速制作':'快速製作','制作':'製作','炼金术':'鍊金術',
           '寻找附近':'尋找附近位置','附近位置':'尋找附近位置','获得方法':'獲得方法',
           '左上 ←':'返回','全部領取':'claim_all'}.get(spot,spot)
    if group in {'currency_wallet','overlay'}:
        from mm_assist.life_execute.ui_nav import locate_edge
        edge='currency_wallet_close_main_hud' if group=='currency_wallet' else 'overlay_x_main_hud'
        return locate_edge({'id':edge},frame,memory_view=native,client_size=client_size) if label=='關閉' else None
    if group == 'inventory' and spot == '道具':label = '分页:道具'
    if group=='obtain_method':
        if _is_coal_vein_spot(spot):label='採礦'
        elif _is_woodcut_spot(spot):label='伐木'
    keys=set(native.get('buttons',{}))|set(native.get('named_buttons',{}))
    if '材料:'+label in keys:label='材料:'+label
    matches=[key for key in keys if fold_zh(key)==fold_zh(label)]
    if len(matches)!=1:return None
    hit=_memory_facility_button(frame,native,matches[0],fid,client_size=client_size)
    return tuple(hit['click_client']) if hit and hit.get('ok') else None


def _marker_view(view):
    native=_view_field(view,'mmml_view') or {};profile=native.get('profile')
    if native.get('diagnostic_only'):return None
    if profile in {'quick_navigator','overlay'}:return native if _popup_node_from_view(view)=='overlay' else None
    if profile=='currency_wallet':return native if _popup_node_from_view(view)=='currency_wallet' else None
    if profile=='hud':return native if _hud_node_from_view(view) else None
    if profile in {'skill','skill_detail'}:return native if _skill_node_from_view(view) else None
    if profile=='item_card':return native if _item_node_from_view(view) else None
    identity=native.get('identity')
    if not isinstance(identity,(tuple,list)) or len(identity)!=5 or type(identity[3]) is not int or identity[3]<1:return None
    names=_active_stack(view,[*identity[:3],identity[4]],4)
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.readers.ui_stack import MMML_STACK_NAMES
    spec=_config()['profiles'].get(profile) if profile else {'class':'AlteringFacilityPopupUIInstance','parents':['CraftingHubPopupUIInstance']}
    if names is None or not spec or not set(names)<=MMML_STACK_NAMES:return None
    instances=[name for name in names if name.endswith('UIInstance')]
    if not any(sorted(instances)==sorted([spec['class'],*parents]) for parents in spec.get('parent_sets',[spec['parents']])):return None
    return native


def _window_size(win):
    size=getattr(win,'width',0),getattr(win,'height',0)
    return size if all(type(v) is int and 100<=v<=16384 for v in size) else None


def locate_spot(node: str, spot: str, frame: Any, *, root: Path | None = None,
                memory_view=None,client_size=None) -> tuple[int, int] | None:
    """当前帧上该可点项的客户区坐标。找不到返回 None。不点击。"""
    _ = root or ROOT
    n = str(node or "")
    s = str(spot or "")
    if memory_view is not None:
        xy = _native_spot(n, s, frame, memory_view, client_size)
        if xy is not None:
            return xy
        return None
    if frame is None or not s:
        return None
    try:
        if n in {'craft_items', 'craft_item_recipe'} and s == '返回':
            return None
        if n == "main_hud" and s == "菜单":
            return _edge_xy(frame, "main_hud_menu_system_menu", "main_hud", "system_menu")
        if n == "currency_wallet" and s == "右上 X":
            return _edge_xy(frame,'currency_wallet_close_main_hud','currency_wallet','main_hud')
        if n == "inventory" and s == "关闭背包":
            return _edge_xy(frame, "inventory_close_main_hud", "inventory", "main_hud")
        if n in ("item_info", "obtain_method") and s == "关闭背包":
            return _edge_xy(frame, "inventory_close_main_hud", "inventory", "main_hud")
        if n == "inventory":
            return None
        if n == "map_dunbarton" and s == "右上 X":
            return _edge_xy(frame, "map_dunbarton_x_main_hud", "map_dunbarton", "main_hud")
    except Exception:
        return None
    return None


_DIRECT_STACK = frozenset(
    {
        "dialog",
        "dialog_skip",
        "system_menu",
        "life_grid",
        "item_info",
        "map",
        "map_dunbarton",
        "map_continent",
        "currency_wallet",
        "craft_quick",
        "craft_hub",
        "craft_make",
        "craft_alchemy",
    }
)
_GRAB_STACK = frozenset({"inventory"})

def _usable_inspect_frame(frame: Any) -> bool:
    if frame is None:
        return False
    try:
        h, w = int(frame.shape[0]), int(frame.shape[1])
    except Exception:
        return False
    return h > 0 and w > 0


def inspect_needs_grab(sn: str, view: Any = None) -> bool:
    """原生角色页等待内存；其余页面按现有识别入口取图。"""
    n = str(sn or "")
    if _hud_node_from_view(view):return False
    if (_popup_node_from_view(view) or {'ButtonCommonPopupInstance','ButtonCommonPopupUIState',
                                      'FacilityResultUIInstance','FacilityResultUIState'}
            & set(_view_field(view,'ui_stack_names') or ())):return False
    if _skill_node_from_view(view) or _item_node_from_view(view):
        return False
    if _craft_node_from_view(view):
        return False
    if n in ("profile", "life_grid"):
        return False
    if n.startswith("profile:"):
        return False
    if n == "map":return False
    if n == "overlay":
        from mm_assist.memory.readers.ui_stack import stack_hud_only

        names = _view_field(view, "ui_stack_names")
        seq = list(names or []) if isinstance(names, (list, tuple)) else []
        return stack_hud_only(seq)
    if (
        n in ("item_info", "obtain_method")
        or n.startswith("item_info:")
        or n.startswith("obtain_method:")
    ):
        return False
    if n == "fine:facility_detail":
        return False
    if n == "fine:facility":
        return True
    return n in _GRAB_STACK or n.startswith("fine:") or n == "craft_shell"


def mem_should_apply_stack(sn: str, held_n: str, *, inflight: bool) -> bool:
    """内存拍是否写出「界面：」。抓屏中途也要能先写出栈页，禁止一直停在 —。"""
    held = str(held_n or "")
    n = str(sn or "")
    if n == "profile" and _profile_shell_fine(held):
        return False
    if n == "life_grid" and _life_grid_fine(held):
        return False
    if n == "fine:craft_hub" and _craft_shell_fine(held):
        return False
    if n == "fine:facility":
        if held == "facility" or (held.startswith("facility:") and not _facility_parts(held)[1]):
            return False
    if n == "fine:facility_recipe" and (
        _facility_page(held) or held == "facility_recipe"
    ):
        return False
    if n == "fine:facility_detail" and _item_info_fine(held):
        return False
    if n == "item_info" and _item_info_fine(held):
        return False
    if n == "obtain_method" and _obtain_method_fine(held):
        return False
    if n == "gather_detail" and _gather_detail_fine(held):
        return False
    if inflight and held and (n in {'profile','life_grid'} or inspect_needs_grab(n)):
        return False
    return True


def map_node_from_type(mt: Any) -> str:
    """MapType is World/Town/Dungeon/MoonGate, never a particular region."""
    return "map"


def _view_or_state(view: Any) -> Any:
    if view is not None:
        return view
    try:
        from mm_assist.perception.state_ui import read_state_ui

        return read_state_ui()
    except Exception:
        return None


def _fine_fallback(sn: str) -> str:
    if sn == "overlay":
        return ""
    if sn == "fine:craft_hub":
        return "craft_shell"
    if sn.startswith("fine:"):
        return sn.split(":", 1)[-1]
    return sn


def _inspect_source(node: str, *, sn: str, tpl: bool, ocr: bool = False) -> str:
    if not node:
        return "pending"
    if tpl:
        return "stack+tpl"
    if ocr:
        return "stack+ocr"
    return "stack"


def _view_field(view: Any, *keys: str) -> Any:
    if view is None:
        return None
    raw = getattr(view, "raw", None)
    for key in keys:
        if hasattr(view, key):
            val = getattr(view, key)
            if val is not None and val != "":
                return val
        if isinstance(raw, dict) and raw.get(key) is not None:
            return raw.get(key)
    return None


def _active_stack(view, identity, size):
    from mm_assist.life_execute.ui_logic import _stack_from_view
    if view is None or getattr(view, "fresh", True) is False or getattr(view, "pid_alive", True) is False:
        return None
    try:
        age = time.time() - float(_view_field(view, "ui_stack_ts") or 0)
    except (TypeError, ValueError):
        return None
    if not native_sample_age_valid(age) or _view_field(view, "ui_stack_error"):
        return None
    if (not isinstance(identity, (tuple, list)) or len(identity) != size
            or any(type(p) is not int or p < 0x10000 for p in identity)):
        return None
    names, ready = _stack_from_view(view)
    return list(names or []) if ready else None


def _hud_node_from_view(view):
    native=_view_field(view,'mmml_view') or {}
    profile=native.get('profile')
    if profile not in {'hud','hud_map'} or native.get('src')!='unity_prefab' or native.get('error'):return ''
    names=_active_stack(view,native.get('identity'),5 if profile=='hud_map' else 8)
    if names is None or not set(names)<={'HudUIStepState','TutorialTooltipUIState'}:return ''
    if not names and not _view_field(view,'ui_stack_empty_ok'):return ''
    buttons=native.get('buttons',{})
    if set(buttons)!=({'地圖'} if profile=='hud_map' else {'選單','背包','快捷鈕','鏡頭'}) or not all(row.get('present') is True for row in buttons.values()):return ''
    return 'main_hud'


def _map_node_from_view(view: Any) -> str:
    """A current listener proves the map; its paired loaded view can refine it."""
    from mm_assist.memory.readers.ui_stack import MAP_LISTENER_COMPANIONS
    names = _active_stack(view, _view_field(view, "map_identity"), 3)
    if names is None:return ""
    if not ("MapUIInstance" in (names or []) and set(names or []) <= MAP_LISTENER_COMPANIONS):
        return ""
    from mm_assist.memory.readers.ui_stack import selected_map_view
    fact = selected_map_view(_view_field(view, "map_view"))
    return fact["node"] if fact else "map"


def _selected_map_view(view: Any) -> dict[str, Any] | None:
    from mm_assist.memory.readers.ui_stack import selected_map_view
    return selected_map_view(_view_field(view, "map_view")) if _map_node_from_view(view) else None


def _craft_items_from_view(frame: Any, view: Any) -> bool:
    native = _marker_view(view) or {}
    return native.get('profile') == 'craft' and '道具' in native.get('texts', ())


def _craft_insect_overlay_from_view(frame: Any, view: Any) -> str:
    from mm_assist.perception.insect_obtain_sense import POTIONS
    native = _marker_view(view) or {}
    if native.get('profile') == 'craft_recipe':
        matches = set(POTIONS.values()).intersection(native.get('texts', ()))
        return 'craft_item_recipe' if len(matches) == 1 else ''
    return ''


def _craft_node_from_view(view: Any) -> str:
    """Only the current active shell's keeper may bypass page images."""
    from mm_assist.memory.readers.ui_stack import craft_node_from_current
    names = _active_stack(view, _view_field(view, "craft_identity"), 5)
    if names is None:return ""
    return craft_node_from_current(names, ready=True, category=_view_field(view, "craft_current_category"))


def _hub_node_from_view(view):
    from mm_assist.perception.process_sense import FACILITY_TITLES
    native=_marker_view(view)
    if not native or native.get('profile')!='hub':return ''
    buttons=native.get('buttons',{})
    return 'craft_hub' if sum(buttons.get(labels[0],{}).get('present') is True for labels in FACILITY_TITLES.values())>=2 else ''


def _profile_node_from_view(view: Any) -> str:
    """A fresh, active, independently paired profile fact; never a retained UI label."""
    from mm_assist.memory.readers.ui_stack import profile_node_from_category
    names = _active_stack(view, _view_field(view, "profile_identity"), 2)
    if names is None:return ""
    return profile_node_from_category(names, ready=True, category=_view_field(view, "profile_category"))


def _obtain_node_from_view(view: Any) -> str:
    from mm_assist.memory.readers.ui_stack import MMML_STACK_NAMES
    native=_view_field(view,'mmml_view') or {}
    identity=native.get('identity');item_identity=native.get('item_identity');item=native.get('item_name')
    if (native.get('profile')!='obtain' or not isinstance(item,str) or not item.strip()
            or item!=item.strip() or len(item)>150 or not isinstance(identity,(list,tuple))
            or len(identity)!=5 or type(identity[3]) is not int or identity[3]<1
            or not isinstance(item_identity,(list,tuple)) or len(item_identity)!=2):return ''
    names=_active_stack(view,[*identity[:3],identity[4],*item_identity],6)
    if names is None or names.count('HowToGetSelectUIInstance')!=1 or not set(names)<=MMML_STACK_NAMES:return ''
    return 'obtain_method:'+item


def _skill_node_from_view(view,frame=None):
    from mm_assist.memory.readers.ui_stack import LIVING_SKILL_STACK_NAMES,LIVING_SKILL_DETAIL_STACK_NAMES
    from mm_assist.memory.readers.living_skill_ui import SKILL_NAMES,SKILL_DETAIL_ACTIONS
    native=_view_field(view,'mmml_view') or {}
    detail=native.get('profile')=='skill_detail'
    if native.get('profile') not in {'skill','skill_detail'} or native.get('skill_id') not in SKILL_NAMES:return ''
    names=_active_stack(view,native.get('identity'),7 if detail else 4)
    allowed=LIVING_SKILL_DETAIL_STACK_NAMES if detail else LIVING_SKILL_STACK_NAMES
    if names is None or names.count('LivingSkillUIInstance')!=1 or not set(names)<=allowed:return ''
    if detail:
        item=native.get('item_name')
        try:
            import math
            caption=SKILL_DETAIL_ACTIONS.get(native['skill_id'],'尋找附近位置')
            button=native['buttons'][caption];x,y,w,h=button['rect'];sw,sh=native['screen_size']
            native_button=(button['present'] is True and type(button['usable']) is bool
                and all(type(button[key]) is int and button[key]>=0x10000 for key in ('control','graphic'))
                and all(math.isfinite(v) for v in (x,y,w,h,sw,sh))
                and 100<=min(sw,sh)<=max(sw,sh)<=16384
                and min(w,h)>=4 and min(x,y)>=0 and x+w<=sw+1 and y+h<=sh+1)
        except (KeyError,TypeError,ValueError):native_button=False
        if (names.count('DetailCardUIInstance')!=1 or not isinstance(item,str) or not item.strip()
                or item!=item.strip() or len(item)>150 or not native_button):return ''
        return 'gather_detail:'+item
    return 'gather_skill:'+native['skill_id']


def _item_node_from_view(view):
    from mm_assist.memory.readers.ui_stack import ITEM_CARD_STACK_NAMES
    native=_view_field(view,'mmml_view') or {}
    if native.get('profile')!='item_card':return ''
    names=_active_stack(view,native.get('identity'),5)
    item=native.get('item_name');sheet=native.get('item_sheet_id')
    if (names is None or names.count('DetailCardUIInstance')!=1 or not set(names)<=ITEM_CARD_STACK_NAMES
            or not isinstance(item,str) or not item.strip() or item!=item.strip() or len(item)>150
            or type(sheet) is not int or not sheet):return ''
    return 'item_info:'+item


def _native_process_node(frame, view, *, client_size=None):
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.readers.ui_stack import MMML_STACK_NAMES
    from mm_assist.perception.process_sense import detect_facility_page, recipes_for_facility, recipe_detail_matches
    native=_view_field(view,'mmml_view') or {}
    identity=native.get('identity')
    listing=native.get('profile') is None and 'named_buttons' in native
    if ((native.get('profile')!='recipe' and not listing) or not isinstance(identity,(list,tuple))
            or len(identity)!=5):return ''
    names=_active_stack(view,[*identity[:3],identity[4]],4)
    spec=({'class':'AlteringFacilityPopupUIInstance','parent_sets':[[],['CraftingHubPopupUIInstance']],
           'parents':['CraftingHubPopupUIInstance']}
          if listing else _config()['profiles']['recipe'])
    if (names is None or not set(names)<=MMML_STACK_NAMES
            or not any(sorted(n for n in names if n.endswith('UIInstance'))==sorted([*parents,spec['class']])
                       for parents in spec.get('parent_sets',[spec['parents']]))
            or not detect_facility_page(frame,memory_view=native,client_size=client_size).get('ok')):return ''
    fid=native['facility']
    if listing:return 'facility:'+fid
    matches={str(row['name']) for row in recipes_for_facility(fid)
             if recipe_detail_matches(native,fid,row['name'],row.get('label',row['name']))}
    from mm_assist.perception.sap_sense import RECIPE
    if fid=='wood' and RECIPE in native.get('texts',()):matches.add(RECIPE)
    return f'facility:{fid}:{matches.pop()}' if len(matches)==1 else ''


def _popup_node_from_view(view):
    from mm_assist.memory.readers.network_ui import TITLE
    native=_view_field(view,'mmml_view') or {}
    identity=native.get('identity')
    profile=native.get('profile')
    if profile=='ingredient_guide':
        from mm_assist.memory.readers.ingredient_guide_ui import INSTANCE,STATE,STACK_NAMES
        names=_active_stack(view,identity,8)
        return ('ingredient_guide' if native.get('src')=='mmml' and native.get('owner_kind')=='ingredient_guide'
                and native.get('present') is True and not native.get('error') and not native.get('diagnostic_only')
                and names and set(names)<=STACK_NAMES and names.count(INSTANCE)==names.count(STATE)==1 else '')
    if profile in {'cash_shop','currency_wallet','quick_navigator'}:
        from mm_assist.memory.readers.overlay_ui import CASH_INSTANCE,CASH_STATE,CASH_STACK_NAMES,CURRENCY_INSTANCE,CURRENCY_STATE,CURRENCY_STACK_NAMES,QUICK_INSTANCE,QUICK_STATE,QUICK_STACK_NAMES
        instance,state,allowed=((QUICK_INSTANCE,QUICK_STATE,QUICK_STACK_NAMES) if profile=='quick_navigator' else
            (CURRENCY_INSTANCE,CURRENCY_STATE,CURRENCY_STACK_NAMES) if profile=='currency_wallet' else (CASH_INSTANCE,CASH_STATE,CASH_STACK_NAMES))
        names=_active_stack(view,identity,8)
        return (('overlay' if profile=='quick_navigator' else profile) if native.get('src')=='mmml' and native.get('owner_kind')==profile
                and native.get('present') is True and not native.get('error') and not native.get('diagnostic_only')
                and names and set(names)<=allowed and names.count(instance)==names.count(state)==1
                and sorted(names)==sorted(native.get('stack_names',())) else '')
    if profile=='overlay':
        if native.get('owner_kind') in {'dungeon_list','dungeon_entry'}:
            from mm_assist.memory.readers.overlay_ui import DUNGEON_STACK_NAMES
            entry=native['owner_kind']=='dungeon_entry';kind='DungeonEntry' if entry else 'DungeonList'
            allowed=DUNGEON_STACK_NAMES if entry else DUNGEON_STACK_NAMES-{'DungeonEntryUIInstance','DungeonEntryUIState'}
            names=_active_stack(view,identity,7)
            return ('overlay' if native.get('src')=='unity_prefab' and native.get('present') is True
                    and not native.get('error') and not native.get('diagnostic_only')
                    and names and set(names)<=allowed and names.count(kind+'UIInstance')==names.count(kind+'UIState')==1
                    and sorted(names)==sorted(native.get('stack_names',())) else '')
        if native.get('owner_kind')=='simple_arrangement':
            from mm_assist.memory.readers.overlay_ui import ARRANGEMENT_INSTANCE,ARRANGEMENT_STACK_NAMES
            names=_active_stack(view,identity,7)
            return ('overlay' if native.get('src')=='mmml' and native.get('present') is True
                    and not native.get('error') and not native.get('diagnostic_only')
                    and names and set(names)<=ARRANGEMENT_STACK_NAMES and names.count(ARRANGEMENT_INSTANCE)==1
                    and names.count('EquipmentInventoryUIInstance')==names.count('EquipmentInventoryUIState')==1
                    and sorted(names)==sorted(native.get('stack_names',())) else '')
        from mm_assist.memory.readers.overlay_ui import STACK_NAMES,INSTANCE,STATE,ABYSS_INSTANCE,ABYSS_STATE,ABYSS_STACK_NAMES,DAILY_INSTANCE,DAILY_STATE,DAILY_STACK_NAMES
        owner=native.get('owner_kind')
        if owner=='abyss_select':INSTANCE,STATE,STACK_NAMES=ABYSS_INSTANCE,ABYSS_STATE,ABYSS_STACK_NAMES
        elif owner=='daily_mission':INSTANCE,STATE,STACK_NAMES=DAILY_INSTANCE,DAILY_STATE,DAILY_STACK_NAMES
        names=_active_stack(view,identity,7)
        return ('overlay' if native.get('src')=='mmml' and owner in {'stella_recommend','abyss_select','daily_mission'}
                and native.get('present') is True and not native.get('error') and not native.get('diagnostic_only')
                and names and set(names)<=STACK_NAMES and names.count(INSTANCE)==names.count(STATE)==1
                and sorted(names)==sorted(native.get('stack_names',())) else '')
    if profile in {'result','result_hud'}:
        if not _marker_view(view):return ''
        try:
            from mm_assist.perception.process_sense import _memory_facility_button
            if native['window']!=identity[4] or list(native['view_root'])!=list(identity[2:4]):return ''
            size=tuple(round(v) for v in native['screen_size'])
            hit=_memory_facility_button(None,native,'確認','',client_size=size)
            return 'overlay' if hit and hit.get('ok') else ''
        except (KeyError,TypeError,ValueError,OverflowError):return ''
    if (profile not in {'network_retry','common_popup'} or native.get('present') is not True
            or (profile=='network_retry' and native.get('title')!=TITLE)
            or not isinstance(identity,(list,tuple)) or len(identity)!=4):return ''
    names=_active_stack(view,identity,4)
    return ('network_retry' if profile=='network_retry' else 'overlay') if names and names.count('ButtonCommonPopupInstance')==1 else ''


def _native_shell_pending(names,node,profile,skill,popup=False,process=False,craft=False):
    return bool(({'LivingSkillUIInstance','LivingSkillUIState'} & set(names or ()) and not skill)
                or ({'ButtonCommonPopupInstance','ButtonCommonPopupUIState',
                     'FacilityResultUIInstance','FacilityResultUIState','StellaPickRecommendUIInstance',
                     'StellaPickRecommendUIState','CashShopUIState','CashShopUIInstance',
                     'CurrencyUIState','CurrencyUIInstance','QuickNavigatorUIState','QuickNavigatorUIInstance',
                     'AbyssDungeonSelectUIInstance','AbyssDungeonSelectUIState',
                     'NewDailyMissionUIInstance','NewDailyMissionUIState','DungeonListUIInstance','DungeonListUIState',
                     'DungeonEntryUIInstance','DungeonEntryUIState'} & set(names or ()) and not popup)
                or (node in {'profile','life_grid'} and not (profile or skill))
                or (node in {'fine:facility','fine:facility_recipe'} and not process)
                or (node in {'fine:craft_hub','craft_shell'} and not craft))


def compute_inspect(
    frame: Any,
    *,
    spot: str = "",
    view: Any = None,
    stack_after: list[str] | None = None,
    client_size: tuple[int,int] | None = None,
) -> dict[str, Any]:
    from mm_assist.life_execute.ui_logic import _stack_from_view
    from mm_assist.memory.readers.ui_stack import stack_compare_key, stack_node

    t0 = time.perf_counter()
    v = view if view is not None else _view_or_state(None)
    names, ready = _stack_from_view(v) if v is not None else (None, False)
    if stack_after is not None:
        after = [str(x) for x in stack_after]
        if stack_compare_key(list(names or [])) != stack_compare_key(after):
            return {
                "node": "",
                "xy": None,
                "stack_names": after,
                "stack_ready": bool(ready),
                "source": "pending",
                "skew": True,
                "stp": None,
                "cost": _inspect_cost(t0),
            }
    popup_node=_popup_node_from_view(v)
    if popup_node:
        return {'node':popup_node,'xy':None,'stack_names':list(names or []),'stack_ready':bool(ready),
                'source':'stack+mem','network_mem':popup_node=='network_retry','popup_mem':True,'stp':None,'cost':_inspect_cost(t0),
                'stack_sampled_ts':_view_field(v,'ui_stack_ts')}
    cat = _view_field(v, "craft_hub_category", "craft_category")
    try:
        cat_i = int(cat) if cat is not None else None
    except (TypeError, ValueError):
        cat_i = None
    empty_ok = bool(_view_field(v, "ui_stack_empty_ok"))
    sn = stack_node(
        list(names or []),
        ready=bool(ready),
        craft_category=cat_i,
        empty_ok=empty_ok,
    )
    _inspect_stack_key.set(stack_compare_key(list(names or [])))
    tpl = False
    ocr = False
    profile_looked = False
    life_looked = False
    profile_mem = _profile_node_from_view(v)
    map_mem = _map_node_from_view(v)
    craft_mem = _craft_node_from_view(v) or _hub_node_from_view(v)
    obtain_mem = _obtain_node_from_view(v)
    skill_mem = _skill_node_from_view(v,frame)
    item_mem = _item_node_from_view(v)
    hud_mem = _hud_node_from_view(v)
    native_process=_native_process_node(frame,v,client_size=client_size) if sn in {'fine:facility','fine:facility_recipe'} else ''
    insect_overlay = (_craft_insect_overlay_from_view(frame, v)
                      if not item_mem and sn in {'fine:facility_detail', 'fine:craft_hub', 'craft_shell'} else '')
    craft_how = ""
    hub_cards = False
    hud_menu_icon = False
    if (not hud_mem and sn in {"main_hud", "overlay"} and ready
            and set(names or []) <= {"HudUIStepState", "TutorialTooltipUIState"}
            and _usable_inspect_frame(frame)):
        from mm_assist.life_execute.repair_dialog import npc_dialog_visible


        if npc_dialog_visible(frame):
            sn = "dialog"
            tpl = True
    if not hud_mem and sn == "main_hud" and not list(names or []):
        hit = frame is not None and locate_spot("main_hud", "菜单", frame) is not None
        if hit:
            hud_menu_icon = True
            tpl = True
        elif not empty_ok:
            sn = ""
    native_pending=_native_shell_pending(names,sn,profile_mem,skill_mem,process=bool(native_process),
        craft=bool(craft_mem or insect_overlay or (_view_field(v,'mmml_view') or {}).get('profile') in {'craft','craft_recipe'}))
    if not ready or not sn or native_pending:
        node = ""
    elif native_node := (hud_mem or item_mem or insect_overlay or native_process or obtain_mem or skill_mem):
        node = native_node
    elif profile_mem:
        node = profile_mem
        profile_looked = True
        life_looked = node == "life_grid"
    elif craft_mem:
        node = craft_mem
        craft_how = "mem"
    elif map_mem:
        node = map_mem
    elif sn == "map":
        node = map_node_from_type(_view_field(v, "map_type"))
    elif sn in ("item_info", "obtain_method"):
        node = sn
    elif sn in _DIRECT_STACK or sn.startswith("stack:") or sn in _GRAB_STACK:
        node = sn
    elif sn in {"craft_shell","fine:craft_hub"} and _craft_items_from_view(frame,v):
        node = "craft_items"
        tpl = True
    elif sn.startswith("fine:"):
        node = _fine_fallback(sn)
    else:
        node = sn
    xy = None
    marker_mem=bool(spot and node.partition(':')[0] in _NATIVE_MARKER_PROFILES and (node!='main_hud' or hud_mem))
    marker_size=client_size or (tuple(reversed(frame.shape[:2])) if hasattr(frame,'shape') else None)
    if marker_mem:
        xy=locate_spot(node,spot,frame,memory_view=_marker_view(v) or {'error':'native_required'},client_size=client_size)
    elif spot and frame is not None:
        xy = locate_spot(node, spot, frame)
    stp_i: int | None = None
    if bool(ready) and node == "main_hud":
        stp_raw = _view_field(v, "stp")
        try:
            stp_i = int(stp_raw) if stp_raw is not None else None
        except (TypeError, ValueError):
            stp_i = None
    return {
        "node": node,
        'native_pending':native_pending,
        "xy": xy,
        'marker_mem':marker_mem,'marker_size':marker_size if marker_mem else None,
        "stack_names": list(names or []),
        "stack_ready": bool(ready),
        "source": "stack+mem" if (profile_mem and node == profile_mem) or map_mem or craft_mem or obtain_mem or skill_mem or native_process or item_mem or hud_mem or insect_overlay else _inspect_source(node, sn=sn, tpl=tpl, ocr=ocr),
        'hud_mem':bool(hud_mem),
        'item_mem':bool(item_mem),
        'process_mem':bool(native_process),
        'skill_mem':bool(skill_mem),
        "obtain_mem": bool(obtain_mem),
        "profile_mem": bool(profile_mem and node == profile_mem),
        "craft_mem": bool(craft_mem),
        "craft_recipe_mem": bool(insect_overlay),
        "map_mem": bool(map_mem),
        "map_view": _selected_map_view(v) if map_mem else None,
        "stack_sampled_ts": _view_field(v, "ui_stack_ts"),
        "stp": stp_i,
        "profile_looked": profile_looked,
        "life_looked": life_looked,
        "craft_how": craft_how,
        "hub_cards": hub_cards,
        "hud_menu_icon": hud_menu_icon,
        "empty_ok": empty_ok,
        "cost": _inspect_cost(t0),
    }


def _stack_sn_from_mem(ms: Any) -> str:
    """内存栈 → 节点；空栈须 empty_ok 才认主界面。"""
    from mm_assist.memory.readers.ui_stack import stack_node

    names = list(getattr(ms, "ui_stack_names", ()) or []) if ms is not None else []
    ready = bool(getattr(ms, "ui_stack_ready", False)) if ms is not None else False
    empty_ok = bool(getattr(ms, "ui_stack_empty_ok", False)) if ms is not None else False
    map_node = _map_node_from_view(ms)
    if map_node:
        return map_node
    return _popup_node_from_view(ms) or _item_node_from_view(ms) or _skill_node_from_view(ms) or _profile_node_from_view(ms) or _craft_node_from_view(ms) or stack_node(names, ready=ready, empty_ok=empty_ok)


def attach_node_inspect(
    parent: Any,
    *,
    get_win: Any,
    grab: Any,
    interval_ms: int = 400,
    stop: Any = None,
    post_ui: Any = None,
) -> Any:
    if post_ui is None:
        from mm_assist.platform.tk_mailbox import TkMailbox

        mailbox = TkMailbox(parent, stop=stop if stop is not None else threading.Event())
        post_ui = mailbox.post
    state = {
        "node": "",
        "inflight": False,
        "kick": False,
        "held": None,
        "hud_streak": 0,
        "memory_key": None,
        "memory_revision": 0,
    }

    def _stopped() -> bool:
        return bool(stop is not None and getattr(stop, "is_set", lambda: False)())

    def _start_work(*, urgent: bool = False) -> None:
        if _stopped():
            return
        from mm_assist.life_plan.snapshot import snapshot_in_progress

        if snapshot_in_progress():
            return
        if state["inflight"]:
            if urgent:
                state["kick"] = True
            return
        state["inflight"] = True
        state["kick"] = False
        threading.Thread(target=_work, args=(state["memory_revision"],),
                         name="node-inspect", daemon=True).start()

    def _apply(payload: dict[str, Any]) -> None:
        if _stopped():
            return
        held, streak = hold_inspect_payload(
            state.get("held") if isinstance(state.get("held"), dict) else None,
            payload,
            hud_streak=int(state.get("hud_streak") or 0),
        )
        state["held"] = held
        state["hud_streak"] = streak
        node = str(held.get("node") or "")
        ready = bool(held.get("stack_ready"))
        stp_raw = held.get("stp")
        try:
            stp_i = int(stp_raw) if stp_raw is not None else None
        except (TypeError, ValueError):
            stp_i = None
        zh = inspect_page_zh(node, stack_ready=ready, stp=stp_i)
        stack_s = ",".join(str(x) for x in (held.get("stack_names") or []))
        zh_key = (zh, stack_s, ready, node)
        if state.get("zh_log") != zh_key:
            state["zh_log"] = zh_key
            cost = held.get("cost") if isinstance(held.get("cost"), dict) else {}
            extra = ""
            if cost:
                extra = " tpl=%s ocr=%s ms=%.0f" % (
                    cost.get("tpl_n", 0),
                    cost.get("ocr_n", 0),
                    float(cost.get("ms") or 0.0),
                )
            log.info(
                "界面：%s ready=%s node=%s stack=%s%s",
                zh,
                ready,
                node or "-",
                stack_s or "-",
                extra,
            )
        try:
            from mm_assist.life_execute.ui_logic import write_inspect_page

            write_inspect_page(
                node if ready else "",
                zh=zh,
                stack_names=list(held.get("stack_names") or []),
                stack_ready=ready,
                source=str(held.get("source") or ""),
                cost=held.get("cost") if isinstance(held.get("cost"), dict) else None,
            )
        except Exception:
            pass
        state["node"] = node

    def _finish_work(payload: dict[str, Any], memory_revision: int) -> None:


        state["inflight"] = False
        if _stopped():
            return
        if memory_revision == state["memory_revision"]:
            _apply(payload)
        if state["kick"]:
            _start_work()

    def _work(memory_revision: int) -> None:


        _work_body(memory_revision)

    def _work_body(memory_revision: int) -> None:
        payload: dict[str, Any] = {
            "node": "",
            "xy": None,
            "stack_names": [],
            "stack_ready": False,
            "source": "pending",
            "stp": None,
        }
        try:
            from mm_assist.life_execute.ui_logic import _stack_from_view
            from mm_assist.memory.readers.ui_stack import stack_node

            view = _view_or_state(None)
            names, ready = _stack_from_view(view) if view is not None else (None, False)
            empty_ok = bool(_view_field(view, "ui_stack_empty_ok")) if view is not None else False
            sn = stack_node(
                list(names or []),
                ready=bool(ready),
                empty_ok=empty_ok,
            )
            page_grab=bool(ready) and inspect_needs_grab(sn,view=view)
            need_grab=page_grab or (bool(ready) and empty_ok and not list(names or []))
            client_size=_window_size(get_win() if get_win else None)
            frame = None
            if need_grab:
                try:
                    frame = grab()
                except Exception:
                    frame = None
            if need_grab:
                view_after = _view_or_state(None)
                names_after, _ready_after = (
                    _stack_from_view(view_after)
                    if view_after is not None
                    else (None, False)
                )
                payload = compute_inspect(
                    frame,
                    view=view,
                    stack_after=list(names_after or []),
                    client_size=client_size,
                )
            else:
                payload = compute_inspect(frame,view=view,client_size=client_size)
        except Exception:
            payload = {
                "node": "",
                "xy": None,
                "stack_names": [],
                "stack_ready": False,
                "source": "pending",
                "stp": None,
            }
        if _stopped():
            state["inflight"] = False
            return
        try:
            post_ui('inspect', _finish_work, payload, memory_revision)
        except Exception:
            state["inflight"] = False

    def _schedule() -> None:
        if _stopped():
            return
        _start_work()
        try:
            parent.after(interval_ms, _schedule)
        except Exception:
            pass

    def apply_from_mem(ms: Any, snap: Any) -> None:
        names = list(getattr(ms, "ui_stack_names", ()) or []) if ms is not None else []
        ready = bool(getattr(ms, "ui_stack_ready", False)) if ms is not None else False
        params = str(getattr(snap, "ui_params", "") or "") if snap is not None else ""
        stp_i: int | None = None
        if "stp=1" in params:
            stp_i = 1
        elif "stp=0" in params:
            stp_i = 0
        sn = _stack_sn_from_mem(ms)
        profile_mem = bool(_profile_node_from_view(ms))
        map_mem = bool(_map_node_from_view(ms))
        craft_mem = bool(_craft_node_from_view(ms))
        skill_mem = bool(_skill_node_from_view(ms))
        item_mem = bool(_item_node_from_view(ms))
        popup_node=_popup_node_from_view(ms);popup_mem=bool(popup_node);network_mem=popup_node=='network_retry'
        try:client_size=_window_size(get_win() if get_win else None)
        except Exception:client_size=None
        memory_key = (sn, ready, tuple(names),
                      bool(getattr(ms, "ui_stack_empty_ok", False)), stp_i,
                      json.dumps(_view_field(ms,'mmml_view'),sort_keys=True),client_size)
        if memory_key != state["memory_key"]:
            state["memory_key"] = memory_key
            state["memory_revision"] += 1
        held_n = str(state.get("node") or "")
        if _native_shell_pending(names,sn,profile_mem,skill_mem,popup_mem):
            _apply(compute_inspect(None,view=ms,client_size=client_size))
            return
        if not (profile_mem or map_mem or craft_mem or skill_mem or item_mem or popup_mem) and not mem_should_apply_stack(sn, held_n, inflight=bool(state["inflight"])):
            return
        if _marker_view(ms):
            _apply(compute_inspect(None,view=ms,client_size=client_size))
            return
        node = sn if ready else ""
        if str(node).startswith("fine:"):
            node = _fine_fallback(node)
        _apply(
            {
                "node": node,
                "xy": None,
                "stack_names": names,
                "stack_ready": ready,
                "source": "stack+mem" if profile_mem or map_mem or craft_mem or skill_mem or item_mem or popup_mem else "stack",
                'network_mem':network_mem,
                'popup_mem':popup_mem,
                "item_mem":item_mem,
                "skill_mem": skill_mem,
                "profile_mem": profile_mem,
                "craft_mem": craft_mem,
                "craft_how": "mem" if craft_mem else "",
                "map_mem": map_mem,
                "map_view": _selected_map_view(ms) if map_mem else None,
                "profile_looked": profile_mem,
                "life_looked": profile_mem and node == "life_grid",
                "stack_sampled_ts": getattr(ms, "ui_stack_ts", 0.0),
                "stp": stp_i if node == "main_hud" else None,
            }
        )

    try:
        parent.after(200, _schedule)
    except Exception:
        pass
    return apply_from_mem
