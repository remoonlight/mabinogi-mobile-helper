
from __future__ import annotations

from mm_assist.memory.readers.ui_stack import native_sample_age_valid

from mm_assist.life_plan.game_stop import operation_monotonic, operation_wall_time

import json
import time
from collections import deque
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

from mm_assist.config import ROOT
from mm_assist.life_execute.ui_logic import UiTarget, graph_node, hud_page_pending, is_craft_shell, observe, Observation, recognized_click_xy, read_inspect_record, resolve_navigation, skip_click, skip_wait_ui_params, ui_param_key
from mm_assist.life_plan.types import ExecuteResult


GRAPH_REL = Path("knowledge") / "ui" / "contracts" / "ui_transition_graph.json"
NAV_WAIT_S = 2.0
HUD_CONTROL_WAIT_S = 60.0
INPUT_LAYER_WAIT_S = 60.0
VERIFY_POLL_S = 0.15
VERIFY_TOTAL_S = 6.0

_ITEM_LIST_SCROLL_MAX = 2
_LAST_ITEM_MISS: dict[str, Any] | None = None

_SKIP_EDGE_IDS = frozenset(
    {"main_hud_bag_inventory", "main_hud_craft_craft_hub"}
)

_NATIVE_EDGES = {
    'obtain_method_back_item_info': ('obtain','關閉'),
    'ingredient_guide_cancel_item_info': ('ingredient_guide','取消'),
    'cash_shop_close_main_hud': ('cash_shop','關閉'),
    'currency_wallet_close_main_hud': ('currency_wallet','關閉'),
    'overlay_x_main_hud': (('overlay','hub','quick_navigator'),'關閉'),
    'system_menu_role_profile': ('menu', '角色'),
    'system_menu_dungeon_overlay': ('menu', '深淵'),
    'system_menu_bag_inventory': ('menu', '背包'),
    'system_menu_craft_craft_hub': ('menu', '製作'),
    'system_menu_x_main_hud': ('menu', '關閉'),
    'profile_life_tab_life_grid': ('profile', '生活技能'),
    'profile_close_main_hud': ('profile', '關閉'),
    'life_grid_close_main_hud': ('profile', '關閉'),
    'life_grid_skill_gather_detail': ('profile', None),
    'craft_hub_x_main_hud': ('hub', '關閉'),
    'craft_shell_x_main_hud': ('hub', '關閉'),
    'inventory_close_main_hud': ('inventory', '關閉'),
    'map_dunbarton_x_main_hud': ('map_controls', '關閉'),
    'gather_skill_close_life_grid': ('skill', '關閉'),
    'gather_detail_close_life_grid': ('skill_detail', '關閉'),
    'item_info_back_inventory': ('item_card', '關閉'),
    'item_info_close_gather_skill': ('item_card', '關閉'),
    'craft_item_recipe_back_craft_items': ('craft_recipe', '返回'),
    'craft_items_back_craft_make': ('craft', '返回'),
    'facility_back_craft_hub': ((None,'recipe'), '返回'),
}


_EDGE_TEMPLATES: dict[str, Path] = {}

_HUD_IDS = {
    "main_hud_menu_system_menu": "menu",
    "main_hud_bag_inventory": "bag",
    "main_hud_craft_craft_hub": "craft",
    "main_hud_map_dunbarton": "map",
}

_EDGE_MEMO: dict[str, tuple[str, float]] = {}
_EDGE_MEMO_S = 5.0


_PENDING_EDGES: dict[str, tuple[str, str, float]] = {}
_PAGE_ALIAS = {
    "facility_recipe": "facility",
}


@lru_cache(maxsize=1)
def _graph(root: str | None = None) -> dict[str, Any]:
    base = Path(root) if root else ROOT
    raw = json.loads((base / GRAPH_REL).read_text(encoding="utf-8"))
    allowed: list[dict[str, Any]] = []
    forbidden: set[tuple[str, str]] = set()
    for edge in raw.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        frm = str(edge.get("from") or "")
        to = str(edge.get("to") or "")
        kind = str(edge.get("kind") or "")
        if kind == "forbidden":
            forbidden.add((frm, to))
            continue
        if kind == "allowed" and frm and to:
            if str(edge.get("id") or "") in _SKIP_EDGE_IDS:
                continue
            allowed.append(edge)
    adj: dict[str, list[dict[str, Any]]] = {}
    for edge in allowed:
        adj.setdefault(str(edge["from"]), []).append(edge)
    return {"allowed": allowed, "forbidden": forbidden, "adj": adj}


def path_edges(src: str, dst: str, *, root: Path | None = None) -> list[dict[str, Any]] | None:
    """最短允许边。禁止边不出现。同源空列表。"""
    from mm_assist.life_execute.ui_logic import graph_node, facility_id_of

    src_n = graph_node(src)
    dst_n = graph_node(dst)
    if src_n == "overlay" and dst_n == "main_hud":
        return [
            {
                "id": "overlay_x_main_hud",
                "from": "overlay",
                "to": "main_hud",
                "kind": "allowed",
                "trigger": {"type": "visible_button", "label": "右上 X", "who": "agent"},
            }
        ]
    src_fac = facility_id_of(src)
    dst_fac = facility_id_of(dst)
    if src_n in {"facility", "facility_recipe"} and dst_n in {"facility", "facility_recipe"}:
        if src_fac and dst_fac and src_fac != dst_fac:
            dst_n = "craft_hub"
        elif src_n == "facility_recipe" and dst_n == "facility":
            return []
    src = "facility" if src_n == "facility_recipe" else src_n
    dst = dst_n
    if src == dst:
        return []
    g = _graph(str(root or ROOT))
    adj: dict[str, list[dict[str, Any]]] = g["adj"]
    if src not in adj and src != dst:
        if src not in {str(e.get("to")) for e in g["allowed"]}:
            return None
    q = deque([(src, [])])
    seen = {src}
    while q:
        cur, hops = q.popleft()
        for edge in adj.get(cur) or []:
            nxt = str(edge["to"])
            if (cur, nxt) in g["forbidden"] or nxt in seen:
                continue
            seen.add(nxt)
            trail = hops + [edge]
            if nxt == dst:
                return trail
            q.append((nxt, trail))
    return None


def note_edge_clicked(eid: str, expect_to: str, *, stage: str = "") -> None:
    key = str(eid or "").strip()
    if not key:
        return
    sent_at = time.time()
    _EDGE_MEMO[key] = (str(expect_to or ""), sent_at)
    if stage:
        _PENDING_EDGES[stage] = (key, str(expect_to or ""), sent_at)


def edge_recently_clicked(eid: str) -> bool:
    key = str(eid or "").strip()
    rec = _EDGE_MEMO.get(key)
    if rec is None:
        return False
    _expect, ts = rec
    if time.time() - float(ts) > _EDGE_MEMO_S:
        _EDGE_MEMO.pop(key, None)
        return False
    return True


def clear_edge_memo_if_arrived(node: str) -> None:
    g = graph_node(node)
    dead = [
        eid
        for eid, (expect, _ts) in list(_EDGE_MEMO.items())
        if (node == expect if ':' in expect else _page_eq(str(expect), g))
    ]
    for eid in dead:
        _EDGE_MEMO.pop(eid, None)


def reset_edge_memo_for_tests() -> None:
    global _LAST_ITEM_MISS
    _EDGE_MEMO.clear()
    _PENDING_EDGES.clear()
    _LAST_ITEM_MISS = None


def _page_eq(a: str, b: str) -> bool:
    ga, gb = graph_node(a), graph_node(b)
    if ga == gb:
        return True
    return _PAGE_ALIAS.get(ga, ga) == _PAGE_ALIAS.get(gb, gb)


def _hud_xy(frame: Any, entry_id: str, *, root: Path | None) -> tuple[int, int] | None:
    from mm_assist.perception.hud_entry_locator import locate_hud_entry
    if entry_id in {'menu','bag','map'}:
        where=resolve_navigation(frame,native_only=True,**({'hud_entry':'map'} if entry_id=='map' else {}))
        return recognized_click_xy(locate_hud_entry({'id':entry_id},frame,root=root,native_where=where))
    return None


def locate_edge(
    edge: dict[str, Any],
    frame: Any,
    *,
    root: Path | None = None,
    skill_id: str = "",
    facility: str = "",
    item_name: str = "",
    memory_view: dict | None = None,
    native_only: bool = False,
    client_size: tuple[int,int] | None = None,
) -> tuple[int, int] | None:
    eid = str(edge.get("id") or "")
    frm = str(edge.get("from") or "")
    to = str(edge.get("to") or "")
    if client_size is not None and (not isinstance(client_size,(tuple,list)) or len(client_size)!=2):return None
    if client_size is not None and hasattr(frame,'shape') and tuple(client_size)!=tuple(reversed(frame.shape[:2])):
        return None
    if memory_view and (memory_view.get('diagnostic_only') or memory_view.get('error')):return None
    selector = _NATIVE_EDGES.get(eid)
    native=memory_view or {}
    if eid=='obtain_method_back_item_info':
        ids=native.get('outside_close_identity',())
        if (native.get('profile')!='obtain' or not isinstance(ids,(list,tuple)) or len(ids)!=9
                or any(type(p) is not int or p<0x10000 for p in ids)):return None
    profile=(selector[0] if eid in {'ingredient_guide_cancel_item_info',
        'cash_shop_close_main_hud','currency_wallet_close_main_hud'} else None)
    if eid=='overlay_x_main_hud' and native.get('profile') in {'overlay','quick_navigator'}:
        profile=native['profile']
        selector=(profile,'關閉')
    if profile is not None:
        ids=native.get('identity',())
        owner=(native.get('owner_kind') if native.get('owner_kind') in {'simple_arrangement','abyss_select','daily_mission','dungeon_list','dungeon_entry'} else 'stella_recommend') if profile=='overlay' else profile
        source='unity_prefab' if owner in {'dungeon_list','dungeon_entry'} else 'mmml'
        if (native.get('profile')!=profile or native.get('src')!=source
                or native.get('owner_kind')!=owner or native.get('present') is not True
                or not isinstance(ids,(list,tuple)) or len(ids)!=(7 if profile=='overlay' else 8)
                or any(type(p) is not int or p<0x10000 for p in ids)):return None
        native_only=True
    if eid=='map_dunbarton_x_main_hud':
        ids=(memory_view or {}).get('identity',())
        owner=(memory_view or {}).get('map_identity',())
        if (not memory_view or memory_view.get('profile')!='map_controls' or memory_view.get('src')!='unity_prefab'
                or not isinstance(ids,(list,tuple)) or len(ids)!=9
                or any(type(p) is not int or p<0x10000 for p in ids)
                or not isinstance(owner,(list,tuple)) or list(ids[1:4])!=list(owner)):return None
        selector=('map_controls','關閉')
        native_only=True
    if selector and not native_only:
        profiles=selector[0] if isinstance(selector[0],tuple) else (selector[0],)
        if not memory_view or memory_view.get('error') or memory_view.get('profile') not in profiles:
            return None
        if eid=='facility_back_craft_hub' and not memory_view.get('facility'):
            return None
        native_only = True
    if native_only:
        from mm_assist.perception.process_sense import _memory_facility_button
        native = memory_view or {}
        options={'client_size':client_size} if client_size is not None else {}
        if edge.get('sap_control'):
            from mm_assist.perception import sap_sense
            return sap_sense.locate(frame, edge['sap_control'], root=root, memory_view=native)
        if edge.get('material_label'):
            from mm_assist.life_plan.node_inspect import _native_spot
            node = edge['material_node']
            if graph_node(node) == 'facility_recipe' and node.split(':', 2)[-1] not in native.get('texts', ()):
                return None
            return _native_spot(node, edge['material_label'], frame, native,**options)
        label = selector[1] if selector else {'main_hud_bag_inventory': '背包', 'main_hud_menu_system_menu': '選單',
                 'system_menu_bag_inventory': '背包', 'system_menu_role_profile': '角色',
                 'system_menu_craft_craft_hub': '製作', 'profile_life_tab_life_grid': '生活技能',
                 'item_info_open_obtain_method': '獲得方法',
                 'gather_detail_open_obtain_method': '獲得方法',
                 'gather_detail_close_life_grid': '關閉', 'gather_skill_close_life_grid': '關閉'}.get(eid)
        if eid == 'life_grid_skill_gather_detail':
            from mm_assist.life_plan.node_inspect import LIFE_GRID_GATHER
            label = next((name for name, sid in LIFE_GRID_GATHER if sid == skill_id), None)
        if frm == 'gather_skill' and to in {'item_info', 'gather_detail'}:
            label = item_name
        if eid == 'craft_hub_card_facility':
            from mm_assist.perception.process_sense import FACILITY_TITLES
            label = FACILITY_TITLES.get(facility, ('',))[0]
        if eid == 'facility_open_recipe':
            from mm_assist.perception.process_sense import _find_recipe, recipe_click_variant
            row = _find_recipe(facility,item_name,variant=recipe_click_variant(item_name),root=root)
            label = row.get('list_label',row.get('label',item_name)) if row else item_name
        if label is None and to == 'main_hud':
            label = '關閉'
        if label is None and '_back_' in eid:
            label = '返回'
        if label is None:
            raw_label = str((edge.get('trigger') or {}).get('label') or '')
            label = {'制作': '製作', '快速制作': '快速製作', '炼金术': '鍊金術'}.get(raw_label, raw_label)
        return recognized_click_xy(_memory_facility_button(frame, native, label, '',**options))
    if memory_view is not None:
        from mm_assist.perception.process_sense import _memory_facility_button, FACILITY_TITLES, _find_recipe, recipe_click_variant
        label=str((edge.get('trigger') or {}).get('label') or '')
        native_label=None
        if memory_view.get('profile')=='hud':
            native_label={'main_hud_menu_system_menu':'選單','main_hud_bag_inventory':'背包'}.get(eid)
            if native_label:return recognized_click_xy(_memory_facility_button(frame,memory_view,native_label,''))
        if memory_view.get('profile')=='hub':
            native_label={'快速制作':'快速製作','制作':'製作','炼金术':'鍊金術'}.get(label,label)
            if eid in {'craft_hub_x_main_hud','craft_shell_x_main_hud','overlay_x_main_hud'}:
                native_label='關閉'
            if eid=='craft_hub_card_facility':
                native_label=FACILITY_TITLES.get(facility,('',))[0]
            if native_label not in {'快速製作','加工','製作','鍊金術','關閉',*(v[0] for v in FACILITY_TITLES.values())}:
                native_label=None
        elif memory_view.get('profile')=='item_card':
            if eid in {'item_info_open_obtain_method','gather_detail_open_obtain_method'}:
                native_label='獲得方法'
        elif 'named_buttons' in memory_view and memory_view.get('profile') not in {'menu','profile'}:
            if edge.get('sap_control')=='recipe_choice':
                native_label='柔軟木材'
            elif eid=='facility_open_recipe':
                row=_find_recipe(facility,item_name,variant=recipe_click_variant(item_name),root=root)
                native_label=row.get('list_label',row.get('label',item_name)) if row else None
        if native_label:
            return recognized_click_xy(_memory_facility_button(frame,memory_view,native_label,''))
    if eid in _HUD_IDS:
        return _hud_xy(frame, _HUD_IDS[eid], root=root)
    if eid == "gather_skill_item_gather_detail" or eid == "gather_skill_item_item_info" or (
        frm == "gather_skill" and to in {"gather_detail", "item_info"}
    ):
        from mm_assist.perception.item_sense import locate_skill_item

        global _LAST_ITEM_MISS
        hit = locate_skill_item(frame, skill_id=skill_id, name=item_name, root=root,
                                memory_view=memory_view or {'error':'native_skill_required'})
        xy = hit.get("click_client") if hit.get("ok") else None
        if isinstance(xy, (list, tuple)) and len(xy) >= 2:
            _LAST_ITEM_MISS = None
            return int(xy[0]), int(xy[1])
        _LAST_ITEM_MISS = hit if isinstance(hit, dict) else None
        return None
    if edge.get('material_label'):
        from mm_assist.life_plan.node_inspect import _native_spot

        node = edge['material_node']
        if (graph_node(node) == 'facility_recipe'
                and node.split(':', 2)[-1] not in (memory_view or {}).get('texts', ())):
            return None
        return _native_spot(node, edge['material_label'], frame,
                            memory_view or {'error': 'native_material_required'})
    if edge.get('sap_control'):
        from mm_assist.perception import sap_sense

        return sap_sense.locate(frame, edge['sap_control'], root=root,
                               **({'memory_view':memory_view} if memory_view is not None else {}))
    if eid == "inventory_item_item_info" or (frm == "inventory" and to == "item_info"):
        from mm_assist.life_plan.node_inspect import locate_spot

        return locate_spot("inventory", item_name or "樹液", frame, root=root)
    if eid == "facility_item_item_info" or (
        frm in {"facility", "facility_recipe"} and to == "item_info"
    ):
        from mm_assist.life_plan.node_inspect import locate_spot

        fid=str(facility or (memory_view or {}).get('facility') or skill_id or 'wood').strip() or 'wood'
        return locate_spot('facility:'+fid,item_name or '樹液',frame,root=root,
                           memory_view=memory_view or {'error':'native_material_required'})
    if eid in {"item_info_open_obtain_method", "gather_detail_open_obtain_method"} or (
        frm in {"item_info", "gather_detail"} and to == "obtain_method"
    ):
        from mm_assist.life_plan.node_inspect import locate_spot

        xy = locate_spot("item_info", "获得方法", frame, root=root)
        if xy is not None:
            return xy
        return locate_spot("gather_detail", "获得方法", frame, root=root)
    if eid == "facility_open_recipe" or (frm == "facility" and to == "facility_recipe"):
        from mm_assist.perception.process_sense import locate_process_recipe, recipe_click_variant

        recipe = str((edge.get("trigger") or {}).get("label") or "").strip()
        if not recipe or recipe in {"配方名", "可见按钮"}:
            recipe = item_name
        hit = locate_process_recipe(
            frame,
            facility=facility,
            name=recipe,
            variant=recipe_click_variant(recipe),
            root=root,
        )
        xy = hit.get("click_client") if hit.get("ok") else None
        if isinstance(xy, (list, tuple)) and len(xy) >= 2:
            return int(xy[0]), int(xy[1])
        return None
    lab = str((edge.get("trigger") or {}).get("label") or "")
    if lab in {"加工", "快速制作", "制作", "炼金术"} and (
        frm.startswith("craft_") or to.startswith("craft_")
    ):
        return None
    if eid == "craft_hub_card_facility" or (frm == "craft_hub" and to == "facility"):
        from mm_assist.perception.process_sense import locate_hub_card

        return recognized_click_xy(locate_hub_card(frame, facility, root=root))
    return None


def _is_skill_item_edge(edge: dict[str, Any]) -> bool:
    eid = str(edge.get("id") or "")
    frm = str(edge.get("from") or "")
    to = str(edge.get("to") or "")
    return eid in {"gather_skill_item_gather_detail", "gather_skill_item_item_info"} or (
        frm == "gather_skill" and to in {"gather_detail", "item_info"}
    )


def _is_sap_nav(item_name: str) -> bool:
    from mm_assist.perception.item_sense import fold_zh

    return fold_zh(item_name) == fold_zh("樹液")


def _sap_hops(node: str, target: str, *, root: Path | None,
              material: str = '樹液') -> list[dict[str, Any]] | None:
    from mm_assist.perception import sap_sense
    from mm_assist.life_plan.recipes import PROCESS_GATHER_SOURCES

    facility, recipe = PROCESS_GATHER_SOURCES.get(material, ('wood', sap_sense.RECIPE))
    recipe_page = f'facility:{facility}:{recipe}'
    card_page, obtain_page = f'item_info:{material}', f'obtain_method:{material}'
    g = graph_node(node)
    t = graph_node(target)
    if g == 'obtain_method':
        return path_edges(node, 'item_info', root=root)
    if g == 'item_info':
        if t == 'obtain_method' and node == card_page:
            control, expect, label = 'obtain_link', obtain_page, '獲得方法'
        else:
            return path_edges(node, 'life_grid', root=root)
    elif g == 'facility_recipe':
        if node == recipe_page and t != 'facility_recipe':
            control, expect, label = 'ingredient', card_page, material
        else:
            return path_edges(node, 'craft_hub', root=root)
    elif node == f'facility:{facility}':
        control, expect, label = 'recipe_choice', recipe_page, recipe
    elif g == 'facility':
        return path_edges(node, 'craft_hub', root=root)
    elif g in {'gather_skill', 'gather_detail'}:
        return path_edges(node, 'life_grid', root=root)
    else:
        return path_edges(node, 'facility', root=root)
    if material != '樹液':
        return [{'id': f'process_material_{control}', 'from': g, 'to': graph_node(expect),
                 'material_node': node, 'material_label': label, 'exact_destination': expect,
                 'trigger': {'type': 'visible_button', 'label': label}}]
    return [{'id': f'sap_{control}', 'from': g, 'to': graph_node(expect),
             'sap_control': control, 'exact_destination': expect,
             'trigger': {'type': 'visible_button', 'label': label}}]


def _production_item_list_drag(x0: int, y0: int, x1: int, y1: int) -> None:
    from mm_assist.config import load_config
    from mm_assist.platform.window import find_window
    from mm_assist.safety.input import drag_client

    cfg = load_config()
    win = find_window(cfg.window.title_substr) or find_window("Mobile") or find_window("瑪奇")
    if win is None:
        return
    if not drag_client(win, int(x0), int(y0), int(x1), int(y1), end_hold_s=0.4):
        raise RuntimeError('drag_rejected: 翻页输入未发出')


def edge_stage(edge: dict[str, Any], *, label: str = "") -> str:
    """换页用边 id；投料/领取/清界面保留中文。边 id 不上状态栏。"""
    lab = str(label or (edge.get("trigger") or {}).get("label") or "")
    eid = str(edge.get("id") or "")
    if "投料" in lab:
        return "投料"
    if "領取" in lab or "领取" in lab:
        return "领取"
    if any(k in lab for k in ("关闭", "退出", "返回", "右上")):
        return "清界面"
    if eid:
        return eid
    from mm_assist.life_execute.ui_logic import is_open_menu_action

    if is_open_menu_action(lab) or "打开菜单" in lab:
        return "进入菜单"
    return lab or "切页"


def _mark_arrived(stage: str) -> None:
    from mm_assist.safety.autofarm_gates import apply_stage_verify

    apply_stage_verify(stage, True)
    _PENDING_EDGES.pop(stage, None)


def _verify_late_edges(where: Any, *, frame_started_at: float) -> None:
    """Only a new frame plus a ready, post-input stack verifies a prior step."""
    if not getattr(where, "stack_ready", False):
        return
    from mm_assist.memory.readers.ui_stack import input_blocking_layers

    if input_blocking_layers(getattr(where, "stack_names", ())):
        return
    sampled = float(getattr(where, "stack_sampled_ts", 0.0) or 0.0)
    now = time.time()
    if sampled <= 0 or not native_sample_age_valid(now - sampled, max_age_s=16.0, future_tolerance_s=0):
        return
    node = str(getattr(where, "node", "") or "")
    if graph_node(node) in {"unknown", "overlay", ""}:
        return
    from mm_assist.life_execute.skill_list import verify_closed_list

    verify_closed_list(where, frame_started_at=frame_started_at)
    for stage, (eid, expect, sent_at) in list(_PENDING_EDGES.items()):
        if frame_started_at <= sent_at or sampled <= sent_at:
            continue
        if (node == expect if ':' in expect else graph_node(node) == graph_node(expect)):
            _mark_arrived(stage)
            _EDGE_MEMO.pop(eid, None)


def _nav_node(where: Any) -> str:
    """menu=1 时「界面：」若仍写主界面，按菜单层走，禁止再点 HUD 菜单。"""
    names = list(getattr(where, "stack_names", ()) or ())
    if any("DungeonList" in n or "DungeonEntry" in n for n in names):
        return "overlay"
    node = graph_node(str(getattr(where, "node", "") or ""))
    if (node == 'facility' and getattr(where, 'stack_ready', False)
            and 'AlteringPanelPopupUIInstance' in names):


        node = 'facility_recipe'
    try:
        menu = int(getattr(where, "menu")) if getattr(where, "menu", None) is not None else None
    except (TypeError, ValueError):
        menu = None
    if menu == 1 and node == "main_hud":
        return "system_menu"
    return node


def _native_edge_check(where,frame,edge,xy,*,root,skill_id,facility,item_name):
    from copy import deepcopy
    if not hasattr(frame,'shape'):
        return None
    size=tuple(reversed(frame.shape[:2]))
    def signature(current):
        view=getattr(current,'mmml_view',None)
        if (not isinstance(view,dict) or not str(current.source).startswith('direct')
                or not current.stack_ready or not native_sample_age_valid(time.time()-current.stack_sampled_ts)
                or not view.get('identity') or (view.get('process_identity') or {}).get('verified') is not True):
            return None
        targets={}
        try:
            vw,vh=view['screen_size'];sx,sy=size[0]/vw,size[1]/vh
            for group in ('buttons','named_buttons'):
                for key,button in view.get(group,{}).items():
                    if not button.get('present') or not button.get('usable') or type(button.get('control')) is not int or button['control']<0x10000:
                        continue
                    x,y,w,h=button['rect']
                    if (round(x*sx+w*sx/2),round(y*sy+h*sy/2))==xy:
                        targets[group,key]=button
        except (KeyError,TypeError,ValueError,ZeroDivisionError):
            return None
        return (current.node,tuple(current.stack_names),tuple(view['identity']),view.get('profile'),
                view.get('owner_kind'),view.get('facility'),view['process_identity'],targets) if targets else None
    def locate(current):
        return locate_edge(edge,None,root=root,skill_id=skill_id,facility=facility,item_name=item_name,
            memory_view=current.mmml_view,native_only=True,client_size=size)
    expected=deepcopy(signature(where))
    if expected is None or locate(where)!=xy:
        return None
    def current():
        latest=resolve_navigation(None,native_only=True,client_size=size)
        return latest if signature(latest)==expected and locate(latest)==xy else None
    return current


def ensure_node(
    target: UiTarget | str,
    *,
    grab: Callable[[], Any],
    click: Callable[[int, int], bool],
    on_progress: Callable[[str], None] | None = None,
    root: Path | None = None,
    already_ok: Callable[[Any], bool] | None = None,
    leave_wrong_page: Callable[[Any], bool] | None = None,
    sleep_fn: Callable[[float], None] | None = None,
    resolve: Callable[..., Any] | None = None,
    drag_fn: Callable[[int, int, int, int], Any] | None = None,
    native_only: bool = False,
) -> ExecuteResult:
    destination = UiTarget(target) if isinstance(target, str) else target
    target, skill_id, facility, item_name = destination.page, destination.skill_id, destination.facility, destination.item_name
    sleeper = sleep_fn or __import__("time").sleep
    resolver = resolve or resolve_navigation
    from mm_assist.perception.item_sense import GATHER_SKILL_IDS, fold_zh
    from mm_assist.perception import sap_sense

    sap_route = ((_is_sap_nav(item_name) and graph_node(target) in {'item_info', 'obtain_method'})
                 or (facility == 'wood' and item_name == sap_sense.RECIPE and graph_node(target) == 'facility_recipe'))
    from mm_assist.life_plan.recipes import PROCESS_GATHER_SOURCES
    material_route = item_name in PROCESS_GATHER_SOURCES and graph_node(target) in {'item_info', 'obtain_method'}
    if _is_sap_nav(item_name):
        if skill_id and skill_id not in GATHER_SKILL_IDS:
            if not facility:
                facility = skill_id
            skill_id = ""
        elif fold_zh(skill_id) == fold_zh("woodcut"):
            skill_id = ""
            facility = facility or "wood"

    def _prog(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    def _path_dst() -> str:
        t = graph_node(target)
        if t == "facility_recipe" and facility:
            return f"facility:{facility}:{item_name}" if item_name else f"facility:{facility}"
        if t == "facility" and facility:
            return f"facility:{facility}"
        if t in {"item_info", "obtain_method", "gather_detail"} and item_name:
            return f"{t}:{item_name}"
        return target

    def _cancelled() -> ExecuteResult | None:
        try:
            from mm_assist.life_execute.ui_act import pump_aborted

            if pump_aborted():
                return ExecuteResult(ok=False, status="cancel", message="已停止操作")
        except Exception:
            pass
        return None

    def _sleep(sec: float) -> ExecuteResult | None:
        hit = _cancelled()
        if hit is not None:
            return hit
        if sleep_fn is not None:
            sleeper(float(sec))
            return _cancelled()
        end = operation_wall_time() + float(sec)
        while operation_wall_time() < end:
            hit = _cancelled()
            if hit is not None:
                return hit
            remaining = end - operation_wall_time()
            if remaining <= 0:
                break
            sleeper(min(0.15, remaining))
        return _cancelled()

    def _wrong_skill(where: Any) -> ExecuteResult | None:
        node = str(getattr(where, "node", "") or "")
        t = graph_node(target)
        skill_pages = {"gather_skill", "item_info", "gather_detail", "obtain_method"}
        if t == "gather_skill" and skill_id and node == "gather_skill":
            return ExecuteResult(False, "unknown_skill", "尚未确认技能名称，不把列表当作目标已到达")
        if t in skill_pages and skill_id and node.startswith("gather_skill:"):
            actual = node.split(":", 1)[1]
            if actual != skill_id:
                return ExecuteResult(False, "wrong_skill", f"当前技能为{actual}，目标为{skill_id}；不在错误列表点击")
        return None

    def _item_token(node: str) -> bool:
        if not item_name:
            return True
        parts = str(node or "").split(":")
        if len(parts) < 2:
            return False
        want = fold_zh(item_name)
        return any(fold_zh(p) == want for p in parts[1:])

    def _wrong_named_detail(full: str) -> bool:
        t = graph_node(target)
        g = graph_node(full)
        if not item_name or t not in {"item_info", "gather_detail", "obtain_method"}:
            return False
        if g not in {"gather_detail", "item_info", "obtain_method"}:
            return False
        if ":" not in full:
            return True
        return not _item_token(full)

    def _at_dest(node: str, frame: Any, where: Any = None) -> bool:
        from mm_assist.life_execute.ui_logic import facility_id_of

        g = graph_node(node)
        t = graph_node(target)
        if t == "craft_hub" and g != "craft_hub":
            return False
        if t in {"gather_detail", "item_info"}:
            return g in {"item_info", "gather_detail"} and _item_token(node)
        if t == "obtain_method":
            return g == "obtain_method" and _item_token(node)
        if t == "facility_recipe":
            return g == "facility_recipe" and _item_token(node) and (
                not facility or facility_id_of(node) == facility
            )
        if t == "facility" and g in {"facility", "facility_recipe"}:
            if already_ok is not None:
                pass
            elif facility:
                return facility_id_of(node) == facility
            else:
                return True
        if g != t:
            return False
        if already_ok is None:
            if t == "craft_hub":
                if (getattr(where, "source", "") == "direct+mem"
                        and getattr(where, "stack_ready", False)
                        and native_sample_age_valid(time.time() - float(getattr(where, "stack_sampled_ts", 0) or 0))):
                    return True
                return False
            return True
        return bool(already_ok(frame))

    def _judge_page(
        nxt_node: str, after: Any, edge: dict[str, Any], from_node: str, stage: str,
        before_where: Any = None, after_where: Any = None,
    ) -> ExecuteResult | None | bool:
        """True=继续轮询；ExecuteResult=结束；None=到了边终点、外层接下一条。"""
        expect_to = str(edge.get("to") or "")


        if graph_node(from_node) in {"item_info", "gather_detail", "obtain_method"}:
            before_names = tuple(getattr(before_where, "stack_names", ()) or ())
            after_names = tuple(getattr(after_where, "stack_names", ()) or ())
            layer = next((name for name in ("IngredientGuideUIInstance", "DetailCardUIInstance")
                          if name in before_names), None)
            if (layer and getattr(before_where, "stack_ready", False)
                    and getattr(after_where, "stack_ready", False)
                    and layer not in after_names
                    and graph_node(nxt_node) in {"item_info", "gather_detail", "inventory",
                        "gather_skill", "life_grid", "facility", "facility_recipe", "main_hud",
                        "craft_item_recipe"}
                    and stage == "清界面"):
                _mark_arrived(stage)
                _EDGE_MEMO.pop(str(edge.get("id") or ""), None)
                return None
        if (graph_node(from_node) == 'craft_item_recipe'
                and graph_node(nxt_node) == 'craft_make'
                and getattr(after_where, 'stack_ready', False)
                and 'CraftingPanelPopupUIInstance' not in getattr(after_where, 'stack_names', ())):


            _mark_arrived(stage)
            _EDGE_MEMO.pop(str(edge.get('id') or ''), None)
            return None
        if target == "craft_hub" and nxt_node == "currency_wallet":
            return ExecuteResult(
                ok=False,
                status="wrong_page",
                message="点製作进了货币页，不是加工六卡",
            )
        exact = edge.get('exact_destination')
        if exact:
            pending = _PENDING_EDGES.get(stage)
            sampled = float(getattr(after_where, 'stack_sampled_ts', 0) or 0)
            if (nxt_node != exact or not getattr(after_where, 'stack_ready', False)
                    or not pending or sampled <= pending[2]):
                return True
            _mark_arrived(stage)
            _EDGE_MEMO.pop(str(edge.get('id') or ''), None)
            if _at_dest(nxt_node, after, after_where):
                return ExecuteResult(True, 'at_node', target)
            return None
        if _at_dest(nxt_node, after, after_where):
            _mark_arrived(stage)
            clear_edge_memo_if_arrived(nxt_node)
            return ExecuteResult(ok=True, status="at_node", message=target)
        detail_pages = {"item_info", "gather_detail"}
        if ((graph_node(expect_to) in detail_pages and graph_node(nxt_node) in detail_pages)
                or _page_eq(nxt_node, expect_to)
                or (graph_node(expect_to) == "life_grid" and graph_node(nxt_node) == "gather_skill")):
            _mark_arrived(stage)
            clear_edge_memo_if_arrived(nxt_node)
            return None
        if (graph_node(expect_to) == "craft_hub" and (graph_node(from_node), graph_node(nxt_node))
                in {("facility_recipe", "facility"), ("facility", "main_hud")}):
            _mark_arrived(stage)
            _EDGE_MEMO.pop(str(edge.get("id") or ""), None)
            return None
        if _page_eq(nxt_node, from_node):
            return True
        if (graph_node(expect_to) == "craft_hub" and is_craft_shell(nxt_node)
                and not is_craft_shell(from_node)):

            _mark_arrived(stage)
            clear_edge_memo_if_arrived(nxt_node)
            return None
        if (
            is_craft_shell(from_node)
            and is_craft_shell(expect_to)
            and is_craft_shell(nxt_node)
        ):

            return True
        return ExecuteResult(
            ok=False,
            status="wrong_page",
            message=f"点后到了{nxt_node}，不是{expect_to}",
        )

    def verify_arrived(
        edge: dict[str, Any], from_node: str, stage: str, before_where: Any = None
    ) -> ExecuteResult | None:
        elapsed = 0.0
        _prog("等新页")
        if sleep_fn is None and resolve is not None and not edge.get('exact_destination'):
            from mm_assist.life_execute.ui_logic import wait_ui_params_refresh

            if not wait_ui_params_refresh(
                root=root, cancelled=lambda: _cancelled() is not None
            ):
                hit = _cancelled()
                if hit is not None:
                    return hit
                return ExecuteResult(
                    ok=False,
                    status="stale_ui",
                    message="点后界面参数未刷新，不继续",
                )
            elapsed = NAV_WAIT_S
        elif sleep_fn is not None:
            hit = _sleep(NAV_WAIT_S)
            if hit is not None:
                return hit
            elapsed = NAV_WAIT_S
        while True:
            started_read = operation_monotonic()
            after = grab()
            nxt_where = resolver(after)
            mismatch = _wrong_skill(nxt_where)
            if mismatch is not None:
                if mismatch.status == "wrong_skill":
                    return None
                return mismatch
            nxt_node = _nav_node(nxt_where)
            nxt_full = str(getattr(nxt_where, "node", "") or "") or nxt_node
            if sleep_fn is None:
                elapsed += operation_monotonic() - started_read
            pending = nxt_node == "unknown" or (nxt_node == "profile" and graph_node(str(edge.get("to"))) in {"life_grid", "gather_skill"})
            judged = True if pending else _judge_page(nxt_full, after, edge, from_node, stage,
                                                      before_where, nxt_where)
            if judged is not True:
                return judged
            if elapsed >= VERIFY_TOTAL_S:
                return ExecuteResult(
                    ok=False,
                    status="nav_verify_timeout",
                    message=f"未及时确认{edge.get('to')}（最后观测{nxt_node}），不再点",
                )
            step = min(VERIFY_POLL_S, VERIFY_TOTAL_S - elapsed)
            hit = _sleep(step)
            if hit is not None:
                return hit
            elapsed += step

    def _try_click_edge(
        edge: dict[str, Any],
        frame: Any,
        node: str,
        label: str,
        *,
        param_key: tuple[str, str] | None,
        before_where: Any = None,
    ) -> ExecuteResult | None | bool:
        """True=四参内容变了重观测；ExecuteResult=结束；None=验页后继续下一条边。"""
        eid = str(edge.get("id") or "")
        if eid=='overlay_x_main_hud' and (getattr(before_where,'mmml_view',None) or {}).get('owner_kind')=='simple_arrangement':
            edge={**edge,'to':'inventory'}
        if eid and edge_recently_clicked(eid):
            return ExecuteResult(
                ok=False,
                status="nav_no_move",
                message=f"已点过{label}，认页前不再点",
            )
        located_where=before_where
        def locate(frame,where):
            nonlocal located_where
            memory=getattr(where,'mmml_view',None)
            point=locate_edge(edge,frame,root=root,skill_id=skill_id,facility=facility,item_name=item_name,
                               **({'native_only':True} if native_only else {}),
                               **({'memory_view':memory} if memory is not None else {}))
            if point is not None:
                located_where=where
            return point
        xy = locate(frame,before_where)
        scrolled = False
        if xy is None and _is_skill_item_edge(edge):
            miss = _LAST_ITEM_MISS
            plan = miss.get("scroll_plan") if isinstance(miss, dict) else None
            clipped = isinstance(miss, dict) and (
                miss.get("reason") == "clipped_row" or miss.get("error") == "clipped_row"
            )
            can_scroll = isinstance(plan, dict) and plan.get("direction") == "down"
            if can_scroll or clipped:
                from mm_assist.perception.item_sense import item_list_scroll_drag_points

                scrolled = True
                n_drag = 0
                while n_drag < _ITEM_LIST_SCROLL_MAX:
                    miss = _LAST_ITEM_MISS
                    plan = miss.get("scroll_plan") if isinstance(miss, dict) else None
                    clipped = isinstance(miss, dict) and (
                        miss.get("reason") == "clipped_row" or miss.get("error") == "clipped_row"
                    )
                    can_scroll = isinstance(plan, dict) and plan.get("direction") == "down"
                    if not (can_scroll or clipped):
                        break
                    if frame is None or getattr(frame, "size", 1) == 0:
                        break
                    try:
                        (x0, y0), (x1, y1) = item_list_scroll_drag_points(frame, step=n_drag)
                    except (AttributeError, TypeError, ValueError):
                        break
                    _prog("下翻详情物")
                    if drag_fn is not None:
                        drag_fn(int(x0), int(y0), int(x1), int(y1))
                    elif sleep_fn is None:
                        _production_item_list_drag(int(x0), int(y0), int(x1), int(y1))
                    n_drag += 1
                    hit = _sleep(0.6)
                    if hit is not None:
                        return hit
                    frame = grab()
                    current = resolver(frame)
                    if _nav_node(current) != node:
                        return True
                    xy = locate(frame,current)
                    if xy is not None:
                        break
                if xy is None:
                    miss = _LAST_ITEM_MISS
                    if isinstance(miss, dict) and (
                        miss.get("reason") == "clipped_row" or miss.get("error") == "clipped_row"
                    ):
                        return ExecuteResult(
                            ok=False,
                            status="clipped_row",
                            message="列表行被裁切，不点击",
                        )
        control_wait = HUD_CONTROL_WAIT_S if node == 'main_hud' and eid in _HUD_IDS else 2.0
        control_deadline = operation_monotonic() + control_wait
        control_elapsed = 0.0
        if xy is None and control_wait == HUD_CONTROL_WAIT_S:
            _prog('等待页面就绪：主界面控件尚未出现')
        wait_controls = resolve is None or control_wait == HUD_CONTROL_WAIT_S
        while (xy is None and not scrolled and wait_controls
               and operation_monotonic() < control_deadline and control_elapsed < control_wait):
            hit = _sleep(VERIFY_POLL_S)
            if hit is not None:
                return hit
            if sleep_fn is not None:
                control_elapsed += VERIFY_POLL_S
            frame = grab()
            current = resolver(frame)
            if _nav_node(current) != node:
                return True
            xy = locate(frame,current)
        if xy is None:
            return ExecuteResult(ok=False, status=label, message=f"找不到{label}")
        if resolve is None and node == "system_menu":
            stable_deadline = operation_monotonic() + 2.0
            while operation_monotonic() < stable_deadline:
                hit = _sleep(0.08)
                if hit is not None:
                    return hit
                frame = grab()
                current=resolver(frame)
                if _nav_node(current) != node:
                    return True
                latest_xy = locate(frame,current)
                stable = (latest_xy is not None and xy is not None
                    and max(abs(latest_xy[0] - xy[0]), abs(latest_xy[1] - xy[1])) <= 4)
                xy = latest_xy
                if stable:
                    break
            else:
                return ExecuteResult(False, "control_unstable", f"{label}仍在移动，不点击")
        if resolve is not None and param_key is not None and not skip_wait_ui_params():
            if ui_param_key(root=root) != param_key:
                return True
        stage = edge_stage(edge, label=label)
        from mm_assist.safety.autofarm_gates import stage_click, _BEFORE_DOWN_ERRORS

        hit = _cancelled()
        if hit is not None:
            return hit
        try:
            from mm_assist.life_plan.game_stop import native_target_input
            current=_native_edge_check(located_where,frame,edge,xy,root=root,skill_id=skill_id,
                facility=facility,item_name=item_name)
            with native_target_input(xy,current,tuple(reversed(frame.shape[:2])) if hasattr(frame,'shape') else None):
                sent = stage_click(stage,click,xy[0],xy[1])
        except Exception as exc:
            if eid and str(exc).split(':', 1)[0] not in _BEFORE_DOWN_ERRORS:
                note_edge_clicked(eid, str(edge.get('exact_destination') or edge.get('to') or ''), stage=stage)
            raise
        if sent is None:
            return ExecuteResult(False,"need_verify",f"{stage}已点两次，需先验画面")
        if not sent:
            hit = _cancelled()
            if hit is not None:
                return hit
            return ExecuteResult(ok=False, status="click_yield", message=f"{label}未点出")
        if eid:
            note_edge_clicked(eid, str(edge.get('exact_destination') or edge.get('to') or ''), stage=stage)
        return verify_arrived(edge, node, stage, before_where)

    last_stage = ""

    for _ in range(10):
        hit = _cancelled()
        if hit is not None:
            return hit
        frame_started_at = time.time()
        frame = grab()
        obs = (observe(frame=frame, root=root, resolve=resolver) if resolve is not None
               else Observation(where=resolver(frame), stamps=(0.0, 0.0), frame=frame))
        from mm_assist.memory.readers.ui_stack import (
            input_blocking_layers, facility_travel_popup_has_only_own_shield,
        )

        blocked_elapsed = 0.0
        while input_blocking_layers(getattr(obs.where, "stack_names", ())):
            if facility_travel_popup_has_only_own_shield(getattr(obs.where, "stack_names", ())):
                break
            _prog("等待系统弹层退出，不点底层")
            if blocked_elapsed >= INPUT_LAYER_WAIT_S:
                return ExecuteResult(False, "click_ui_blocked", "系统弹层未退出，不点底层")
            started_wait = operation_monotonic()
            hit = _sleep(VERIFY_POLL_S)
            if hit is not None:
                return hit
            frame_started_at = time.time()
            frame = grab()
            obs = Observation(where=resolver(frame), stamps=(0.0, 0.0), frame=frame)
            blocked_elapsed += (VERIFY_POLL_S if sleep_fn is not None else operation_monotonic() - started_wait)
        pending_elapsed = 0.0
        while resolve is None and _nav_node(obs.where) == "unknown" and pending_elapsed < VERIFY_TOTAL_S:
            started_wait = operation_monotonic()
            hit = _sleep(VERIFY_POLL_S)
            if hit is not None:
                return hit
            frame_started_at = time.time()
            frame = grab()
            obs = Observation(where=resolver(frame), stamps=(0.0, 0.0), frame=frame)
            pending_elapsed += (VERIFY_POLL_S if sleep_fn is not None else operation_monotonic() - started_wait)
        where = obs.where
        if hud_page_pending(where):
            return ExecuteResult(False, "input_layer_wait", "等待HUD页面就绪，不关闭未识别画面")
        _verify_late_edges(where, frame_started_at=frame_started_at)
        names = list(getattr(where, "stack_names", ()) or ())
        from mm_assist.life_execute.ui_act import (
            confirm_go_facility_popup,
            dismiss_facility_result,
            stack_has_common_popup,
            stack_has_facility_result,
        )

        if stack_has_common_popup(names=names or None):
            if native_only:
                return ExecuteResult(False, 'need_verify', '原生导航等待当前弹窗处理')
            go = confirm_go_facility_popup(
                click, grab, on_progress=on_progress, root=root, names=names or None
            )
            if go is not None:
                return go
            continue
        if stack_has_facility_result():
            if native_only and (getattr(where, 'source', '') != 'direct+mem'
                    or (getattr(where, 'mmml_view', None) or {}).get('profile') not in {'result', 'result_hud'}):
                return ExecuteResult(False, 'need_verify', '原生导航等待结果层关闭')
            options=({'memory_for':lambda frame:getattr(resolver(frame),'mmml_view',None)}
                     if getattr(where,'mmml_view',None) is not None else {})
            dismissed = dismiss_facility_result(click, grab, on_progress=on_progress, root=root,**options)
            if dismissed is not None:
                return dismissed
            continue
        mismatch = _wrong_skill(where)
        if mismatch is not None:
            if mismatch.status == "wrong_skill":


                back = ensure_node(UiTarget("life_grid"), grab=grab, click=click,
                    on_progress=on_progress, root=root, sleep_fn=sleep_fn, resolve=resolve,
                    **({'native_only': True} if native_only else {}))
                if not back.ok:
                    return back
                continue
            return mismatch
        node = _nav_node(where)
        full_node = str(getattr(where, "node", "") or "") or node
        if _at_dest(full_node, frame, where):
            _mark_arrived(last_stage)
            clear_edge_memo_if_arrived(node)
            return ExecuteResult(ok=True, status="at_node", message=target)
        if node == target:
            if already_ok is None and graph_node(target) == "craft_hub":


                return ExecuteResult(
                    ok=False,
                    status="wrong_tab",
                    message="不是加工档",
                )
            if already_ok is None:
                from mm_assist.life_execute.ui_logic import facility_id_of as _fid

                fac_mismatch = (
                    graph_node(target) == "facility"
                    and bool(facility)
                    and _fid(full_node) != facility
                )
                if not fac_mismatch and not (
                    item_name and graph_node(target) in {"gather_detail", "facility_recipe", "item_info", "obtain_method"}
                ):
                    _mark_arrived(last_stage)
                    clear_edge_memo_if_arrived(node)
                    return ExecuteResult(ok=True, status="at_node", message=target)
            parent = {"facility": "craft_hub", "gather_detail": "life_grid", "facility_recipe": "craft_hub", "item_info": "gather_skill", "obtain_method": "item_info"}.get(target)
            if parent is None:
                _mark_arrived(last_stage)
                clear_edge_memo_if_arrived(node)
                return ExecuteResult(ok=True, status="at_node", message=target)
            if graph_node(node) == "facility" and graph_node(target) == "facility":
                from mm_assist.life_execute.ui_logic import facility_id_of as _fid2

                seen_facility = _fid2(full_node)
                known_wrong = bool(facility and seen_facility) and seen_facility != facility
                if not known_wrong and (leave_wrong_page is None or not leave_wrong_page(frame)):
                    return ExecuteResult(
                        ok=False,
                        status="need_verify",
                        message="设施身份未确认，不退页",
                    )
            hops = path_edges(node, parent, root=root)
            if not hops:
                return ExecuteResult(ok=False, status="wrong_page", message=f"已在{target}但不是目标页")
            edge = hops[0]
            label = str((edge.get("trigger") or {}).get("label") or edge.get("id") or "切界面")
            _prog(f"离开错误页 {label}")
            moved = _try_click_edge(
                edge, frame, node, label, param_key=ui_param_key(root=root) if resolve is not None else None,
                before_where=where,
            )
            if moved is True:
                continue
            if moved is not None:
                return moved
            continue
        if node == "unknown" and resolve is not None:
            rec = read_inspect_record(root=root)
            zh = str((rec or {}).get("zh") or "")
            if "主界面-待机" in zh or "主界面-动作中" in zh:
                node = "main_hud"
            elif "菜单" in zh:
                node = "system_menu"
        if node in {"unknown", "dialog"}:
            bits = where.bits() if callable(getattr(where, "bits", None)) else ""
            return ExecuteResult(
                ok=False,
                status="unknown_ui",
                message=f"未认出界面，不点（{bits}）",
            )
        src = full_node if node == graph_node(full_node) else node
        if _wrong_named_detail(full_node):
            hops = path_edges(src, "life_grid", root=root)
            if not hops:
                hops = path_edges(src, "gather_skill", root=root)
            if not hops:
                return ExecuteResult(
                    ok=False,
                    status="wrong_page",
                    message=f"已在{full_node}但不是目标{target}",
                )
        elif node == "overlay" and graph_node(target) not in {"overlay", "main_hud"}:
            hops = path_edges("overlay", "main_hud", root=root)
        elif material_route:
            hops = _sap_hops(src, target, root=root, material=item_name)
        elif sap_route:
            hops = _sap_hops(src, target, root=root)
        elif graph_node(target) == "inventory":
            gsrc = graph_node(src)
            if gsrc in {"facility", "facility_recipe"}:
                hops = path_edges(src, "craft_hub", root=root)
            elif gsrc in {
                "gather_skill",
                "gather_detail",
                "life_grid",
                "profile",
                "craft_hub",
            }:
                hops = path_edges(src, "main_hud", root=root)
            else:
                hops = path_edges(src, _path_dst(), root=root)
        elif (
            graph_node(target) == "facility_recipe"
            and graph_node(src) in {"facility", "facility_recipe"}
            and facility
        ):
            from mm_assist.life_execute.ui_logic import facility_id_of as _fid_nav

            src_fid = _fid_nav(src) or _fid_nav(full_node)
            if src_fid and src_fid != facility:
                hops = path_edges(src, "craft_hub", root=root)
            else:
                hops = path_edges(src, _path_dst(), root=root)
        else:
            hops = path_edges(src, _path_dst(), root=root)
        if hops is None:
            return ExecuteResult(
                ok=False,
                status="no_path",
                message=f"{node}→{target} 无允许边（见 ui_transition_review）",
            )
        if not hops:
            if _at_dest(full_node, frame, where):
                _mark_arrived(last_stage)
                clear_edge_memo_if_arrived(node)
                return ExecuteResult(ok=True, status="at_node", message=target)
            leave = {
                "gather_detail": "life_grid",
                "item_info": "gather_skill",
                "obtain_method": "item_info",
            }.get(graph_node(node), "craft_hub")
            hops = path_edges(node, leave, root=root)
            if not hops:
                return ExecuteResult(
                    ok=False,
                    status="wrong_page",
                    message=f"已在{node}但不是目标{target}",
                )
        edge = hops[0]
        label = str((edge.get("trigger") or {}).get("label") or edge.get("id") or "切界面")
        if skip_click(node, label, menu=getattr(where, "menu", None)):
            continue
        _prog(label)
        moved = _try_click_edge(
            edge, frame, node, label, param_key=ui_param_key(root=root) if resolve is not None else None,
            before_where=where,
        )
        if moved is True:
            continue
        if moved is not None:
            return moved
    return ExecuteResult(ok=False, status="nav_timeout", message=f"未到达{target}")
