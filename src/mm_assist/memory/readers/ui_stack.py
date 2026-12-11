"""IL2CPP 只读：当前打开的 UI 状态栈。

主链：当前 PresentationSingleton → UIStateService → 八层状态栈。
旁路：UIAPI.Stacking.players 与 listeners 中的当前有效地图。
探针：``python -m mm_assist.tools.il2cpp_ui_stack_probe``
"""

from __future__ import annotations

import json
import logging
import re
import struct
import threading
import time
from contextlib import ExitStack
from importlib import import_module
from dataclasses import dataclass, field
from typing import Any

from mm_assist.knowledge_paths import ui_config
from mm_assist.memory.il2cpp import module_base, parse_int, resolve_klass, read_il2cpp_string
from mm_assist.memory.process import (
    close_handle,
    find_game_pid,
    open_process,
    process_handle_alive,
    read_identity,
    read_mem,
    read_ptr,
    read_u32,
    read_u8,
)

log = logging.getLogger(__name__)

_LINE_CACHE_S = 0.2
_PLAYERS_THROTTLE_S = 0.35
_UI_READERS = {
    'facility':('facility_ui','read_active_facility'),
    'craft_render':('facility_ui','read_active_craft_render'),
    'skill':('living_skill_ui','read_living_skill'),
    'item_card':('item_card_ui','read_item_card'),
    'ingredient_guide':('ingredient_guide_ui','read_ingredient_guide'),
    'inventory':('inventory_ui','read_inventory'),
    'windows':('mmml_windows','read_mmml_windows'),
    'task_state':('life_tasks','read_task_state'),
    'fishing':('fishing','read_fishing'),
    'stop':('mmml_windows','read_stop_ui'),
    'network':('network_ui','read_network_dialog'),
    'popup':('network_ui','read_button_dialog'),
    'overlay':('overlay_ui','read_overlay'),
    'cash_shop':('overlay_ui','read_cash_shop'),
    'currency_wallet':('overlay_ui','read_currency_wallet'),
    'quick_navigator':('overlay_ui','read_quick_navigator'),
    'dialogue':('dialogue_ui','read_dialogue_keywords'),
    'repair':('repair_ui','read_repair'),
    'hud':('hud_icons','read_hud_ui'),
    'hud_map':('hud_icons','read_hud_map_ui'),
    'map':('map_ui','read_map_controls'),
    'map_npc':('map_ui','read_map_npc'),
    'map_marker':('map_ui','read_map_marker'),
    'map_place':('map_ui','read_map_marker'),
}

_ULARA_WORLD_RESOURCES = frozenset({"WorldMap@v1_5", "WorldMap@v2"})


def _read_current_state_stacks(snapshot,ga,presentation_rva,*,skip=(),active_only=(),craft_category_offset=None):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    o=_Objects(snapshot)
    klass=resolve_klass(snapshot.handle,ga,presentation_rva)
    root=o.typed(o.ptr(o.ptr(klass+0xb8)),'PresentationSingleton')
    if o.ptr(root)!=klass:raise ValueError('presentation binding')
    service=o.link(root,'<UIStateService>k__BackingField','UIStateService')
    group=o.link(service,'stackGroup','UIStateStackGroup')
    def table(key):
        obj=o.link(group,key,'Dictionary`2')
        if o.integer(o.field(obj,'_freeCount'))!=0:raise ValueError('stack removed entry')
        o.integer(o.field(obj,'_version'))
        pairs=o.dictionary(obj,integer_keys=True)
        if len(pairs)!=8 or {key for key,value in pairs}!=set(range(8)):
            raise ValueError('stack layers')
        return dict(pairs)
    stacks=table('stackTable');apis=table('apiTable');names=[];category=None;objects={}
    if len(set(stacks.values()))!=8:raise ValueError('duplicate stack')
    for key,stack in sorted(stacks.items()):
        o.typed(stack,'UIStateStack');api=o.typed(apis[key],'UIStateStackAPI')
        if o.link(api,'stack')!=stack or o.integer(o.field(api,'stackType'))!=key:
            raise ValueError('stack api binding')
        o.flag(o.field(stack,'<IsActive>k__BackingField'))
        states=o.link(stack,'stateList','List`1');size=o.integer(o.field(states,'_size'))
        values=o.link(states,'_items');o.integer(o.field(states,'_version'))
        if not 0<=size<=128 or o.integer(values+0x18)<size:raise ValueError('state list bound')
        for i in range(size):
            state=o.ptr(values+0x20+8*i);name=o.name(state)
            if not name:raise ValueError('state class')
            if name in skip:continue
            if name in active_only and not o.flag(state+0x10):continue
            objects.setdefault(name,[]).append(state)
            if name not in names:names.append(name)
            if name=='CraftingHubUIState' and craft_category_offset is not None:
                value=o.integer(state+craft_category_offset)
                if value in CRAFT_CAT_VALID:category=value
    return stacks,names,category,objects


def selected_map_view(fact: Any) -> dict[str, Any] | None:
    """Names come from the active map UI, never the player's current location."""
    if not isinstance(fact, dict):
        return None
    kind = fact.get("map_type")
    resource = fact.get("resource_name")
    titles = fact.get("titles")
    if type(kind) is not int or kind not in (1, 2, 3, 4) or not isinstance(resource, str) or not resource:
        return None
    key = {1: "world", 2: "town", 3: "dungeon"}.get(kind)
    title = re.sub(r"<[^>]*>", "", str((titles or {}).get(key, ""))).strip() if isinstance(titles, dict) else ""
    node = "map"
    if kind == 1 and resource in _ULARA_WORLD_RESOURCES and title == "歐拉大陸":
        node = "map_continent"
    elif kind == 2 and resource == "Dunbarton" and title == "杜巴頓":
        node = "map_dunbarton"
    return {**fact, "selected_title": title, "node": node}


def _cfg() -> dict[str, Any]:
    return json.loads(ui_config("il2cpp_ui_stack.json").read_text(encoding="utf-8"))


def read_c_string(hproc, addr: int, *, max_len: int = 160) -> str:
    if not addr or addr < 0x10000:
        return ""
    raw = read_mem(hproc, addr, max_len)
    if not raw:
        return ""
    i = raw.find(b"\x00")
    blob = raw if i < 0 else raw[:i]
    try:
        return blob.decode("ascii")
    except UnicodeDecodeError:
        return blob.decode("utf-8", errors="replace")


def klass_simple_name(hproc, obj: int, name_off: int) -> str:
    if not obj:
        return ""
    klass = read_ptr(hproc, obj)
    if not klass or klass < 0x10000:
        return ""
    name_ptr = read_ptr(hproc, klass + name_off)
    raw = read_c_string(hproc, name_ptr or 0)
    if not raw:
        return ""
    if "." in raw:
        raw = raw.rsplit(".", 1)[-1]
    return raw


def label_for(class_name: str, labels: dict[str, str]) -> str:
    name = (class_name or "").strip()
    if not name:
        return ""
    return str(labels.get(name) or name)


def format_stack_line(
    class_names: list[str],
    labels: dict[str, str] | None = None,
) -> str:
    """栈顶在左：有中文映射用中文，否则完整类名。"""
    if not class_names:
        return "主界面"
    labs = labels or {}
    shown: list[str] = []
    for raw in reversed(class_names):
        lab = label_for(raw, labs)
        if lab and lab not in shown:
            shown.append(lab)
    return " > ".join(shown) if shown else "主界面"


HUD_STEP_NAME = "HudUIStepState"
TUTORIAL_TOOLTIP_NAME = "TutorialTooltipUIState"


RESULT_OVERLAY_NAMES = frozenset({'ClearResultUIInstance', 'ClearResultUIState', 'ClearRankUIState'})


INPUT_BLOCKING_NAMES = frozenset({"ToyTransparentLayerUIInstance", "ToyTransparentLayerUIState",
    "ToyDimLayerUIInstance", "ToyDimLayerUIState", "ClickShieldInstance", "ClickShieldUIState"})


def input_blocking_layers(names: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    return tuple(n for n in (names or ()) if n in INPUT_BLOCKING_NAMES)


def facility_travel_popup_has_only_own_shield(names: list[str] | tuple[str, ...] | None) -> bool:
    """The identified common popup may receive input; its underlying page may not."""
    ordered = list(names or ())
    active = set(ordered)
    return ("ButtonCommonPopupInstance" in active
            and "AlteringFacilityPopupUIInstance" in active
            and all(ordered.index(n) < ordered.index("ButtonCommonPopupInstance")
                    for n in ("AlteringFacilityPopupUIInstance", "AlteringPanelPopupUIInstance",
                              "FacilityResultUIInstance") if n in active)
            and set(input_blocking_layers(names)) <= {"ClickShieldUIState", "ClickShieldInstance"})


INVENTORY_NAMES = frozenset(
    {
        "EquipmentInventoryUIState",
        "EquipmentInventoryUIInstance",
        "InventoryUIInstance",
    }
)
INVENTORY_STACK_NAMES = INVENTORY_NAMES | frozenset({
    'HudUIStepState', 'TutorialTooltipUIState', 'UILayerHideState', 'SizeAdjustmentSender',
})


def inventory_stack_supported(names):
    return names.count('EquipmentInventoryUIInstance') == 1 and set(names) <= INVENTORY_STACK_NAMES


DIALOGUE_NAMES = frozenset(
    {"DialogueInteractionUIState", "DialoguePlayerComponent"}
)
SIDE_NAV_NAMES = frozenset(
    {"SideNavigationUIState", "SideNavigationUIInstance"}
)
PROFILE_NAMES = frozenset({"NewProfileUIState", "NewProfileUIInstance"})
_PROFILE_SHELL_NAMES = PROFILE_NAMES | frozenset({
    "HudUIStepState", "TutorialTooltipUIState", "UILayerHideState", "SizeAdjustmentSender",
})
_PROFILE_CATEGORY_NODES = {0: "profile:info", 1: "profile:combat", 2: "life_grid", 3: "profile:career"}
LIVING_SKILL_STACK_NAMES=_PROFILE_SHELL_NAMES | frozenset({'LivingSkillUIInstance','LivingSkillUIState'})
LIVING_SKILL_DETAIL_STACK_NAMES=LIVING_SKILL_STACK_NAMES | frozenset({'DetailCardUIInstance','DetailCardUIState'})


def profile_node_from_category(names, *, ready: bool, category: int | None) -> str:
    """Only the verified four-tab shell; skill lists/details and unknown layers fall back."""
    seq = set(names or [])
    if (not ready or type(category) is not int or "NewProfileUIInstance" not in seq
            or not seq <= _PROFILE_SHELL_NAMES):
        return ""
    return _PROFILE_CATEGORY_NODES.get(category, "")


LIFE_SKILL_NAMES = frozenset(
    {
        "LivingSkillUIState",
        "LivingSkillUIInstance",
        "LivingSkillLevelUpUIState",
    }
)
REPAIR_NAMES = frozenset(
    {
        "EquipmentRepairListUIInstance",
        "EquipmentRepairUIInstance",
        "EquipmentRepairListUIState",
    }
)
MAP_STACK_NAMES = frozenset({"MapUIInstance", "MapUIState", "MapLocationPanelUIState",
                             "MapLocationPanelUIInstance"})
MAP_LISTENER_COMPANIONS = MAP_STACK_NAMES | {"HudUIStepState", "TutorialTooltipUIState"}
SKIP_BUTTON_NAME = "SkipButtonUIState"
HOWTO_NAMES = frozenset({"HowToGetSelectUIState", "HowToGetSelectUIInstance"})
DETAIL_CARD_NAME = "DetailCardUIState"
DETAIL_CARD_INSTANCE_NAME = "DetailCardUIInstance"
CURRENCY_NAME = "CurrencyUIState"
CURRENCY_NAMES = frozenset({CURRENCY_NAME, "CurrencyUIInstance"})
_DISPLAY_STACK = (
    "CashShopUIState",
    "CashShopUIInstance",
    "EventUIState",
    "ToyHudZeroLayerUIState",
    "PostBoxUIState",
    "NewDailyMissionUIState",
    "DungeonListUIInstance",
    "DungeonEntryUIInstance",
    "DungeonListUIState",
    "DungeonEntryUIState",
)
_CRAFT_PREFIXES = ("CraftingHub", "Facility", "Altering")
CRAFT_CAT_VALID = frozenset({0, 1, 2, 3})
CRAFT_CURRENT_SHELL_NAMES = frozenset({"CraftingHubUIInstance", "CraftingHubPopupUIInstance",
    "CraftingHubUIState", "HudUIStepState", "TutorialTooltipUIState", "UILayerHideState"})


def craft_node_from_current(names, *, ready: bool, category: int | None) -> str:
    seq = list(names or [])
    if (not ready or type(category) is not int or category not in CRAFT_CAT_VALID
            or seq.count("CraftingHubPopupUIInstance") != 1
            or not set(seq) <= CRAFT_CURRENT_SHELL_NAMES):
        return ""
    return {0:"craft_quick", 1:"craft_hub", 2:"craft_make", 3:"craft_alchemy"}[category]

CRAFT_PANEL_NAMES = frozenset({"AlteringPanelPopupUIInstance"})
CRAFT_FACILITY_NAMES = frozenset({"AlteringFacilityPopupUIInstance"})
CRAFT_FACILITY_STATE_FALLBACK = frozenset({"CraftingHubAlteringFacilityPanelState"})
MMML_STACK_NAMES = CRAFT_CURRENT_SHELL_NAMES | _PROFILE_SHELL_NAMES | SIDE_NAV_NAMES | frozenset({
    'AlteringFacilityPopupUIInstance','AlteringPanelPopupUIInstance','CraftingFacilityPopupUIInstance',
    'CraftingPanelPopupUIInstance','FacilityResultUIInstance','FacilityResultUIState',
    'CraftingHubAlteringState','CraftingHubAlteringFacilityState','CraftingHubAlteringFacilityPanelState',
    'CraftingHubAlteringSelectState','CraftingHubAlteringFocusState','CraftingHubCraftingState',
    'CraftingHubCraftingFacilityState','CraftingHubCraftingFacilityPanelState',
    'CraftingHubCraftingSelectState','CraftingHubCraftingFocusState',
    'DetailCardUIInstance','DetailCardUIState','HowToGetSelectUIInstance','HowToGetSelectUIState',
    'EquipmentInventoryUIInstance','EquipmentInventoryUIState'})
ITEM_CARD_STACK_NAMES=(MMML_STACK_NAMES-{'HowToGetSelectUIInstance','HowToGetSelectUIState',
                                      'FacilityResultUIInstance','FacilityResultUIState'}) | INVENTORY_NAMES
CRAFT_HUB_SHELL_NAMES = frozenset(
    {"CraftingHubPopupUIInstance", "CraftingHubUIInstance"}
)
COMMON_POPUP_NAMES = frozenset(
    {"ButtonCommonPopupInstance", "ButtonCommonPopupUIState"}
)


def stack_common_popup(names: list[str] | None) -> bool:
    """领取后「附近没有设施、要前往吗」这类通用确认弹窗。"""
    seq = _stack_seq(names)
    return any(n in COMMON_POPUP_NAMES for n in seq)


def stack_craft_hub(names: list[str]) -> bool:
    return any(n.startswith(_CRAFT_PREFIXES) for n in names)


def _stack_craft_item_focus(names: list[str]) -> bool:
    """制作物品明细：CraftingHub*Focus*。Select / 六卡 / FacilityPanel 不是明细。"""
    for n in names:
        if not n.startswith("CraftingHub") or "Focus" not in n:
            continue
        if "Select" in n or "FacilityPanel" in n:
            continue
        return True
    return False


def _stack_facility_detail(names: list[str]) -> bool:
    """加工层上的 DetailCardUIInstance：配方原料卡，不是背包物品详情。"""
    seq = _stack_seq(names)
    if DETAIL_CARD_INSTANCE_NAME not in seq:
        return False
    if stack_inv(seq) or _stack_craft_item_focus(seq):
        return False
    return stack_craft_hub(seq)




def craft_node_from_stack(
    names: list[str],
    *,
    craft_category: int | None = None,
) -> str:
    """制作栈且无物品明细：配方 Popup→fine:facility_recipe，设施 Popup→fine:facility。

    有 Hub 壳 Popup/实例且无设施 Popup 时，即使残留 PanelState 也是 fine:craft_hub。
    仅 PanelState、无 Hub 壳实例才弱证据兜底 fine:facility。CraftingHubUIState 不算壳。
    fine:craft_hub 是「制作壳待分 Tab」，不是终态「制作-加工」。category 不进认页。
    """
    del craft_category
    seq = _stack_seq(names)
    if _stack_craft_item_focus(seq):
        return ""
    if any(n in CRAFT_PANEL_NAMES for n in seq):
        return "fine:facility_recipe"
    if any(n in CRAFT_FACILITY_NAMES for n in seq):
        return "fine:facility"
    if any(n in CRAFT_HUB_SHELL_NAMES for n in seq):
        return "fine:craft_hub"
    if any(n in CRAFT_FACILITY_STATE_FALLBACK for n in seq):
        return "fine:facility"
    if stack_craft_hub(seq):
        return "fine:craft_hub"
    return ""


def _stack_seq(names: list[str] | None) -> list[str]:
    return [str(n) for n in (names or []) if n]


def stack_left_overlay(names: list[str] | None) -> bool:
    """已离开主界面：有 Hud，或已有菜单/背包/对话/制作等离开层（堆扫未带到 Hud 时仍算离开）。"""
    seq = _stack_seq(names)
    if input_blocking_layers(seq) or any(n in RESULT_OVERLAY_NAMES for n in seq):
        return True
    if not seq:
        return False
    if HUD_STEP_NAME in seq:
        return True
    if SKIP_BUTTON_NAME in seq or any(n in HOWTO_NAMES for n in seq) or DETAIL_CARD_NAME in seq:
        return True
    if any(n in CURRENCY_NAMES or n in REPAIR_NAMES for n in seq):
        return True
    if stack_dlg(seq) or any(n.startswith("DialogueInteraction") for n in seq):
        return True
    if stack_inv(seq) or stack_menu(seq) or stack_craft_hub(seq):
        return True
    if any(n in MAP_STACK_NAMES for n in seq):
        return True
    if any(n in LIFE_SKILL_NAMES or n in PROFILE_NAMES for n in seq):
        return True
    if any(n in _DISPLAY_STACK for n in seq):
        return True
    return False


def stack_node(
    names: list[str] | None,
    *,
    ready: bool,
    craft_category: int | None = None,
    empty_ok: bool = False,
) -> str:
    """栈就绪后的栏上节点。未就绪返回空串。离开层先于「无 Hud=主界面」。

    empty_ok 仅在调用方已确认空栈（连续两拍、无玩家离开层）时为 True，才把空串认成 main_hud。
    """
    if not ready:
        return ""
    seq = _stack_seq(names)
    if not seq:
        return "main_hud" if empty_ok else ""
    if input_blocking_layers(seq) or any(n in RESULT_OVERLAY_NAMES for n in seq):
        return "overlay"
    if SKIP_BUTTON_NAME in seq:
        return "dialog_skip"
    if stack_dlg(seq) or any(n.startswith("DialogueInteraction") for n in seq):
        return "dialog"
    if any(n in HOWTO_NAMES for n in seq):
        return "obtain_method"
    if DETAIL_CARD_NAME in seq or _stack_craft_item_focus(seq):
        return "item_info"
    if "MapLocationPanelUIState" in seq or any(n in MAP_STACK_NAMES for n in seq):
        return "map"
    if DETAIL_CARD_INSTANCE_NAME in seq and stack_inv(seq):
        return "item_info"
    if stack_inv(seq):
        return "inventory"
    if stack_menu(seq):
        return "system_menu"
    if any(n in LIFE_SKILL_NAMES for n in seq):
        return "life_grid"
    if any(n in PROFILE_NAMES for n in seq):
        return "profile"
    if any(n in CURRENCY_NAMES for n in seq):
        return "currency_wallet"
    if any(n in REPAIR_NAMES for n in seq):
        return "overlay"
    if _stack_facility_detail(seq):
        return "fine:facility_detail"
    crafted = craft_node_from_stack(seq, craft_category=craft_category)
    if crafted:
        return crafted
    for cls in _DISPLAY_STACK:
        if cls in seq:
            return "stack:CashShopUIState" if cls == "CashShopUIInstance" else f"stack:{cls}"
    if HUD_STEP_NAME in seq:
        return "overlay"
    return "main_hud"


def stack_kind(
    names: list[str] | None, *, ready: bool, empty_ok: bool = False
) -> str | None:
    """栈就绪后的粗类。未就绪返回 None，禁止把空栈当主界面。

    overlay = 已离开主界面但还没有更细类名（未采页 fail-closed）。
    empty_ok 默认 False，现有调用行为不变。
    """
    if not ready:
        return None
    seq = _stack_seq(names)
    node = stack_node(seq, ready=True, empty_ok=empty_ok)
    if node in ("dialog", "dialog_skip"):
        return "dialog"
    if node in ("inventory", "item_info", "obtain_method"):
        return "inventory"
    if any(n in REPAIR_NAMES for n in seq):
        return "repair"
    if node in ("fine:life_grid", "life_grid"):
        return "life_skill"
    if node == "profile":
        return "profile"
    if node in (
        "fine:craft_hub",
        "fine:facility",
        "fine:facility_recipe",
        "fine:facility_detail",
        "craft_hub",
        "craft_shell",
        "craft_quick",
        "craft_make",
        "craft_alchemy",
        "facility_recipe",
    ) or str(node).startswith("facility"):
        return "craft_hub"
    if node == "map_dunbarton" or str(node).startswith("map"):
        return "map"
    if node == "system_menu":
        return "side_nav"
    if node == "main_hud":
        return "main"
    return "overlay"


def left_main_hud(names: list[str] | None) -> bool | None:
    """已离开主界面。names 为 None 表示未就绪。"""
    if names is None:
        return None
    return stack_left_overlay(names)


def stack_inv(names: list[str]) -> bool:
    return any(n in INVENTORY_NAMES for n in names)


def stack_dlg(names: list[str]) -> bool:
    return any(n in DIALOGUE_NAMES for n in names)


def stack_menu(names: list[str]) -> bool:
    """系统侧栏。不当「离开主界面」用。"""
    return any(n in SIDE_NAV_NAMES for n in names)


def stack_compare_key(names: list[str]) -> str:
    """换页对拍：去掉 HudUIStepState 后排序拼接。"""
    bits = sorted(n for n in names if n and n != HUD_STEP_NAME)
    return "|".join(bits)


def stack_hud_only(names: list[str] | None) -> bool:
    """去掉 Hud 与教程提示后栈为空：主界面候选（仍须菜单图标+两拍）。"""
    seq = _stack_seq(names)
    rest = [n for n in seq if n not in (HUD_STEP_NAME, TUTORIAL_TOOLTIP_NAME)]
    return bool(seq) and not rest


_LIST_COUNT_MAX = 32


def _mmlist_count(handle, list_ptr: int, off: dict[str, int], n_arr: int) -> int:
    """System.List 的 _size 在 0x18；MMList 同槽是 version，真 size 在 0x1C。"""
    size_list = int(read_u32(handle, list_ptr + off["MMList._size"]) or 0)
    size_mm = int(read_u32(handle, list_ptr + (off.get("MMList.size") or 0x1C)) or 0)
    cap_ok = n_arr if n_arr > 0 else _LIST_COUNT_MAX

    def _ok(n: int) -> bool:
        return 0 < n <= _LIST_COUNT_MAX and n <= cap_ok

    if _ok(size_list):
        return size_list
    if _ok(size_mm):
        return size_mm
    return 0


@dataclass
class UiStackSnap:
    names: list[str] = field(default_factory=list)
    line: str = "—"
    n: int = 0
    error: str = ""
    stacking: int = 0
    ready: bool = False
    craft_category: int | None = None
    craft_current_category: int | None = None
    craft_identity: tuple[int, ...] | None = None
    profile_category: int | None = None
    profile_identity: tuple[int, int] | None = None
    map_identity: tuple[int, int, int] | None = None
    map_view: dict[str, Any] | None = None
    sampled_ts: float = 0.0
    empty_confirmed: bool = False
    cost_ms: dict[str, float] = field(default_factory=dict)
    process_identity: dict = field(default_factory=dict)
    mmml_view: dict | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "line": self.line,
            "n": self.n,
            "names": list(self.names),
            "error": self.error,
            "stacking": hex(self.stacking) if self.stacking else "0",
            "ready": self.ready,
            "craft_category": self.craft_category,
            "craft_current_category": self.craft_current_category,
            "craft_identity": self.craft_identity,
            "profile_category": self.profile_category,
            "profile_identity": self.profile_identity,
            "map_identity": self.map_identity,
            "map_view": self.map_view,
            "sampled_ts": self.sampled_ts,
            "empty_confirmed": self.empty_confirmed,
            "cost_ms": dict(self.cost_ms),
            "process_identity": dict(self.process_identity),
        }


_SHARED_READER = None
_SHARED_READER_LOCK = threading.Lock()


def native_sample_age_valid(age, *, max_age_s=1.5, future_tolerance_s=.05):
    return -future_tolerance_s <= age <= max_age_s


def sample_in_window(sampled, after, *, clock, inclusive_after=False,
                     future_tolerance_s=0., max_age_s=None):
    lower = after <= sampled if inclusive_after else after < sampled
    if not lower:
        return False
    upper = clock()
    if future_tolerance_s:
        upper += future_tolerance_s
    if not sampled <= upper:
        return False
    return max_age_s is None or clock() - sampled <= max_age_s


def stack_pair_current(before, after, process_identity):
    return bool(before.ready and after.ready and not before.error and not after.error
                and before.names == after.names and before.process_identity
                and before.process_identity == after.process_identity == process_identity)


def native_ui_reader(reader, snap, size, *, watch=False, hud_entry=''):
    if not watch and not getattr(reader, '_h', 0):return lambda: None, ''
    names=set(snap.names)
    if names<={'HudUIStepState','TutorialTooltipUIState'} and (names or snap.empty_confirmed):
        role,method='hud','read_hud_map_ui' if not watch and hud_entry=='map' else 'read_hud_ui'
        read=getattr(reader,method,None)
    else:
        overlay={'IngredientGuideUIInstance':'read_ingredient_guide_ui',
            'QuickNavigatorUIInstance':'read_quick_navigator_ui','CurrencyUIInstance':'read_currency_wallet_ui',
            'CashShopUIInstance':'read_cash_shop_ui'}
        overlay_name=next((method for name,method in overlay.items() if name in names),'read_overlay_ui')
        routes=(
            ('map',not watch and size is not None and snap.map_identity and 'MapUIInstance' in names
                and names<=MAP_LISTENER_COMPANIONS,'read_map_ui'),
            ('popup','ButtonCommonPopupInstance' in names,'read_popup_ui'),
            ('overlay',names & (overlay.keys() | {'StellaPickRecommendUIInstance','SimpleArrangementUIPopup',
                'AbyssDungeonSelectUIInstance','NewDailyMissionUIInstance','DungeonListUIInstance','DungeonEntryUIInstance'}),overlay_name),
            ('skill','LivingSkillUIInstance' in names and names<=LIVING_SKILL_DETAIL_STACK_NAMES,'read_skill_ui'),
            ('card','DetailCardUIInstance' in names and names<=ITEM_CARD_STACK_NAMES,'read_item_card_ui'),
            ('inventory',inventory_stack_supported(snap.names),'read_inventory_ui'),
            ('auto',names and names<=MMML_STACK_NAMES and (not watch or any(n.endswith('UIInstance') for n in names)),
                'read_mmml_ui'))
        for role,enabled,method in routes:
            if not enabled:continue
            read=getattr(reader,method,None)
            if role=='popup':read=read or getattr(reader,'read_network_ui',None)
            if read is not None or watch:break
        else:return lambda: None, ''
    def read_native():
        current_method=(next((m for n,m in overlay.items() if n in snap.names),'read_overlay_ui')
            if watch and role=='overlay' else method)
        current=getattr(reader,current_method) if watch and role=='skill' else getattr(reader,current_method,None) if watch else read
        if watch and role=='popup':current=current or getattr(reader,'read_network_ui',None)
        if current is None or size is None and role!='auto':return None
        if role=='auto':return current('auto') or reader.read_facility_ui()
        fact=current(*size)
        if role=='map':
            return fact if (isinstance(fact,dict) and fact.get('profile')=='map_controls'
                and fact.get('src')=='unity_prefab' and not fact.get('error') and not fact.get('diagnostic_only')
                and isinstance(fact.get('map_identity'),(list,tuple))
                and tuple(fact['map_identity'])==tuple(snap.map_identity)) else None
        return fact if role not in {'popup','overlay'} or fact and fact.get('present') else None
    return read_native, role


def shared_ui_stack_reader():
    """显示与导航共用定位结果；read(force=True) 仍读取当前游戏状态。"""
    global _SHARED_READER
    with _SHARED_READER_LOCK:
        if _SHARED_READER is None:
            _SHARED_READER = Il2CppUiStackReader()
        return _SHARED_READER


class Il2CppUiStackReader:
    def __init__(self) -> None:
        raw = _cfg()
        self._module = str(raw.get("module") or "GameAssembly.dll")
        self._rva = {k: parse_int(v) for k, v in (raw.get("typeinfo_rva") or {}).items()}
        self._off = {k: parse_int(v) for k, v in (raw.get("offsets") or {}).items()}
        self._labels = {
            str(k): str(v) for k, v in (raw.get("labels") or {}).items() if str(v).strip()
        }
        self._skip = {str(x) for x in (raw.get("skip_names") or []) if str(x).strip()}
        self._active_only = {
            str(x) for x in (raw.get("active_only_names") or []) if str(x).strip()
        }
        self._h = None
        self._pid: int | None = None
        self._ga: int | None = None
        self._state_stacks: list[int] = []
        self._state_names=([],None)
        self._state_objects={}
        self._native_epoch=0
        self._hud_owner=None;self._hud_metadata={}
        self._empty_streak = 0
        self._lock = threading.Lock()
        self._read_gate = threading.RLock()
        self._cached_players: tuple[list[str], int] = ([], 0)
        self._next_players = 0.0
        self._last_snap: UiStackSnap | None = None
        self._last_read_ts = 0.0
        self._log_key: tuple[Any, ...] | None = None
        self.last_error: str | None = None
        self.last_timing: dict[str, float] = {}

    def close(self) -> None:
        with self._read_gate, self._lock:
            self._native_epoch=getattr(self,'_native_epoch',0)+1
            self._hud_owner=None;self._hud_metadata={}
            h = self._h
            self._h = None
            self._ga = None
            self._pid = None
            self._state_stacks = []
            self._state_names=([],None)
            self._state_objects={}
            self._empty_streak = 0
        if h:
            close_handle(h)

    def _ensure(self) -> bool:
        if self._h and self._ga and self._pid and process_handle_alive(self._h):
            try:
                read_identity(self._h, self._pid)
                return True
            except OSError as exc:
                self.close()
                self.last_error = str(exc)
                return False
        if self._h:
            self.close()
        pid = find_game_pid()
        if not pid:
            self.last_error = "process_not_found"
            return False
        self.close()
        try:
            h = open_process(pid)
        except OSError as exc:
            self.last_error = str(exc)
            return False
        if not h:
            self.last_error = "open_process_failed"
            return False
        ga = module_base(pid, self._module)
        if not ga:
            close_handle(h)
            self.last_error = "gameassembly_not_found"
            return False
        self._pid = pid
        self._h = h
        self._ga = ga
        self._last_snap = None
        return True

    def _read_ptr_list(self, list_ptr: int, *, cap: int = 12, h=None) -> list[int]:
        handle = h if h is not None else self._h
        assert handle is not None
        off = self._off
        if not list_ptr:
            return []
        items = read_ptr(handle, list_ptr + off["MMList._items"])
        if not items:
            return []
        n_arr = int(read_u32(handle, items + off["Il2CppArray.max_length"]) or 0)
        size = _mmlist_count(handle, list_ptr, off, n_arr)
        if size <= 0:
            return []
        n = min(int(size), int(n_arr or size), cap)
        vec = items + off["Il2CppArray.vector"]
        out: list[int] = []
        for i in range(n):
            p = read_ptr(handle, vec + i * 8)
            if p and p > 0x10000:
                out.append(int(p))
        return out

    def _ensure_state_stacks(self) -> bool:
        from mm_assist.memory.process import MemorySnapshot
        snapshot=MemorySnapshot(self._h,deadline=time.perf_counter()+.18)
        try:
            stacks,names,category,objects=_read_current_state_stacks(snapshot,self._ga,self._rva['PresentationSingleton'],
                skip=self._skip,active_only=self._active_only,craft_category_offset=self._off['CraftingHubUIState.CategoryType'])
            if not snapshot.validate():raise ValueError('stack changed or expired')
            with self._lock:
                self._state_stacks=list(stacks.values());self._state_names=(names,category)
                self._state_objects=objects
            self.last_error=None
            return True
        except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
            with self._lock:
                self._state_stacks=[];self._state_names=([],None);self._empty_streak=0
                self._state_objects={}
            self.last_error='current_stacks:'+str(exc)
            return False

    def _names_from_state_lists(self) -> tuple[list[str], int | None]:
        return self._state_names

    def _names_from_players(self) -> tuple[list[str], int]:
        assert self._h is not None and self._ga is not None
        api_rva = self._rva.get("UIAPI") or 0
        api_klass = resolve_klass(self._h, self._ga, api_rva)
        if not api_klass:
            return [], 0
        sf = read_ptr(self._h, api_klass + self._off["Il2CppClass.static_fields"])
        if not sf or sf < 0x10000:
            return [], 0
        stacking = read_ptr(self._h, sf + self._off["UIAPI.static.Stacking"]) or 0
        svc_rva = self._rva.get("UIStackingService") or 0
        svc_klass = resolve_klass(self._h, self._ga, svc_rva) if svc_rva else 0
        if not stacking:
            return [], 0
        name_off = self._off["Il2CppClass.name"]
        if svc_klass and read_ptr(self._h, stacking) != svc_klass:
            svc_nm = klass_simple_name(self._h, stacking, name_off)
            if svc_nm and svc_nm != "UIStackingService":
                return [], int(stacking)
        inst_off = self._off["UIStackingPlayer.instance"]
        names: list[str] = []
        players = self._read_ptr_list(
            read_ptr(self._h, stacking + self._off["UIStackingService.players"]) or 0
        )
        for player in players:
            inst = read_ptr(self._h, player + inst_off)
            nm = klass_simple_name(self._h, inst or 0, name_off)
            if not nm:
                nm = klass_simple_name(self._h, player, name_off)
            if nm:
                names.append(nm)
        return names, int(stacking)

    def _stacking_entries(self, stacking, member):
        from mm_assist.memory.process import MemorySnapshot
        from mm_assist.memory.readers.living_skill_ui import _Objects
        h,off=self._h,self._off
        o=_Objects(MemorySnapshot(h,deadline=float('inf')))
        def name(p):return klass_simple_name(h,p or 0,off['Il2CppClass.name'])
        api=resolve_klass(h,self._ga,self._rva['UIAPI'])
        sf=o.ptr(api+off['Il2CppClass.static_fields'])
        if o.ptr(sf+off['UIAPI.static.Stacking'])!=stacking or name(stacking)!='UIStackingService':
            raise ValueError('stacking binding')
        collection=o.ptr(stacking+off[member]);items=o.ptr(collection+off['MMList._items'])
        o.integer(collection+off['MMList._size'])
        size=o.integer(collection+off['MMList.size']);cap=o.integer(items+off['Il2CppArray.max_length'])
        if not 0<size<=cap<=128:raise ValueError('stacking list bound')
        entries=[o.ptr(items+off['Il2CppArray.vector']+8*i) for i in range(size)]
        return o,api,entries,name

    def _active_map_listener(self, stacking: int) -> tuple[int, int, int] | None:
        if not stacking or not self._h or not self._ga:
            return None
        off=self._off
        try:
            o,api,entries,name=self._stacking_entries(stacking,'UIStackingService.listeners')
            maps=[p for p in entries if name(p)=='MapUIInstance']
            if len(maps)!=1:return None
            inst=maps[0]
            hud=o.ptr(inst+off['MapUIInstance.hudUIStepState'])
            scope=o.ptr(inst+off['MapUIInstance.mapShowHideResourceScope'])
            resource=o.ptr(scope+off['MapResourceScope.ResourceScope'])
            if (name(hud)!='HudUIStepState' or name(scope)!='MapResourceScope'
                    or name(resource)!='UIResourceScope'
                    or not o.flag(inst+off['MapUIInstance.isComponentCreated'])
                    or not o.flag(inst+off['MapUIInstance.isRegisteredAsStackingListener'])
                    or o.flag(resource+off['UIResourceScope.isDestroyed'])):
                return None
            if resolve_klass(o.snapshot.handle,self._ga,self._rva['UIAPI'])!=api or not o.snapshot.validate():
                return None
            return inst,scope,resource
        except Exception:
            return None

    def _active_map_view(self, stacking: int, identity: tuple[int, int, int]) -> dict[str, Any] | None:
        """Double-read the displayed map through its active instance; no heap candidates."""
        h, off = self._h, self._off
        try:
            def typed(p, expected):
                if not p or p < 0x10000 or klass_simple_name(h, p, off["Il2CppClass.name"]) != expected:
                    raise ValueError("map association unavailable")
                return p

            def sample():
                links = []
                def link(parent, field, expected):
                    p = typed(read_ptr(h, parent + off[field]), expected)
                    links.append((parent, field, p))
                    return p
                inst = identity[0]
                ctx = link(inst, "MapUIInstance.ctx", "UIInstanceContext`1")
                builder = link(ctx, "MapUIContext.ComponentBuilder", "MapUIInstanceComponentBuilder")
                stage = link(builder, "MapUIInstanceComponentBuilder.gameStageEntityComponents", "GameStageEntityComponents")
                current = link(stage, "GameStageEntityComponents.CurrentViewingMapUIComponent", "CurrentViewingMapUIComponent")
                image = link(inst, "MapUIInstance.mapImageUI", "MapImageUI")
                if read_u8(h, image + off["MapImageUI.IsLoadingMap"]) != 0:
                    return None
                meta = link(image, "MapImageUI.MapModel.Meta", "MapModelMeta")
                button = link(inst, "MapUIInstance.mapButtonUI", "MapButtonUI")
                slot = link(button, "MapButtonUI.UISlot", "MapButtonUISlot")
                fact = {key: read_u32(h, current + off["CurrentViewingMapUIComponent." + field])
                        for key, field in (("map_type", "MapType"), ("geo_key", "GeoDataKey"),
                            ("world_key", "WorldDataKey"), ("viewing_channel", "ViewingChannelSheetId"),
                            ("game_space", "GameSpaceSheetId"), ("additional_channel", "AdditionalViewingChannelSheetId"),
                            ("moon_gate", "CurrentMoonGateSheetId"), ("current_channel", "CurrentChannelSheetId"))}
                resource = read_ptr(h, meta + off["MapModelMeta.ResourceName"])
                fact["resource_name"] = read_il2cpp_string(h, resource, max_chars=128) if resource else None
                fact["titles"] = {}
                for key, field in (("world", "TitleWorldText"), ("town", "TitleTownText"), ("dungeon", "TitleDungeonText")):
                    if "MarqueeTextLabelSlot.SourceText" in off:
                        label_field = {"world": "WorldMapMarqueeLabel", "town": "TownMapMarqueeLabel",
                                       "dungeon": "DungeonMapMarqueeLabel"}[key]
                        label = link(slot, "MapButtonUISlot." + label_field, "MarqueeTextLabelSlot")
                        text = link(label, "MarqueeTextLabelSlot.SourceText", "UIText")
                    else:
                        text = link(slot, "MapButtonUISlot." + field, "UIText")
                    raw = read_ptr(h, text + off["UIText.rawText"])
                    fact["titles"][key] = read_il2cpp_string(h, raw, max_chars=128) if raw else ""
                if any(v is None for k, v in fact.items() if k != "titles") or not selected_map_view(fact):
                    return None
                return links, fact

            first = sample()
            if not first or sample() != first or self._active_map_listener(stacking) != identity:
                return None
            return first[1]
        except Exception:
            return None

    def _active_profile(self, stacking: int) -> tuple[int, tuple[int, int]] | None:
        if not stacking or not self._h or not self._ga:
            return None
        off=self._off
        try:
            o,_,entries,name=self._stacking_entries(stacking,'UIStackingService.players')
            instances=[];names=[]
            for player in entries:
                if name(player)!='UIStackingPlayer':return None
                inst=o.ptr(player+off['UIStackingPlayer.instance'])
                instances.append(inst);names.append(name(inst))
            profiles=[inst for inst,kind in zip(instances,names) if kind=='NewProfileUIInstance']
            if len(profiles)!=1:return None
            inst=profiles[0];vm=o.ptr(inst+off['NewProfileUIInstance.viewModelComponent'])
            if name(vm)!='ProfileUIViewModelComponent':return None
            category=o.integer(vm+off['ProfileUIViewModelComponent.currentTopCategory'])
            if not profile_node_from_category(names,ready=True,category=category) or not o.snapshot.validate():
                return None
            return category,(inst,vm)
        except Exception:
            return None

    def _active_craft(self, stacking: int) -> tuple[int, tuple[int, ...]] | None:
        """Field sources: dump.cs CraftingHubPopupUIInstance/UIViewModelComponent,
        CraftingHubUIComponent/UIKeeper and MMMLUIHandle.
        """
        if not stacking or not self._h or not self._ga:
            return None
        h, off = self._h, self._off
        deadline = time.perf_counter() + 0.12
        from mm_assist.memory.process import MemorySnapshot
        snapshot = MemorySnapshot(h, deadline=deadline)
        named = {}
        def u32(addr):return struct.unpack('<I', snapshot.read(addr, 4))[0]
        def u8(addr):return snapshot.read(addr, 1)[0]
        def ptr(addr):
            p = struct.unpack('<Q', snapshot.read(addr, 8))[0]
            if p < 0x10000:
                raise ValueError("craft pointer")
            return p
        def name(p):
            if time.perf_counter() > deadline:
                raise ValueError("craft read budget")
            result = klass_simple_name(h, p, off["Il2CppClass.name"])
            if named.setdefault(p, result) != result:
                raise ValueError("craft class changed while reading")
            return result
        try:
            api = resolve_klass(h, self._ga, self._rva["UIAPI"])
            sf = ptr(api + off["Il2CppClass.static_fields"])
            if ptr(sf + off["UIAPI.static.Stacking"]) != stacking or name(stacking) != "UIStackingService":
                return None
            players = ptr(stacking + off["UIStackingService.players"])
            items = ptr(players + off["MMList._items"])
            u32(players + off["MMList._size"])
            size = u32(players + off["MMList.size"])
            cap = u32(items + off["Il2CppArray.max_length"])
            if not 0 < size <= 16 or not size <= cap <= 128:
                return None
            instances = []
            for i in range(size):
                player = ptr(items + off["Il2CppArray.vector"] + 8*i)
                if name(player) != "UIStackingPlayer":
                    return None
                inst = ptr(player + off["UIStackingPlayer.instance"])
                instances.append((inst, name(inst)))
            if not craft_node_from_current([nm for _, nm in instances], ready=True, category=0):
                return None
            popups = [obj for obj, nm in instances if nm == "CraftingHubPopupUIInstance"]
            if len(popups) != 1:
                return None
            popup = popups[0]
            component = ptr(popup + off["CraftingHubPopupUIInstance.component"])
            vmc = ptr(popup + off["CraftingHubPopupUIInstance.viewModelComponent"])
            handle = ptr(popup + off["CraftingHubPopupUIInstance.handle"])
            vm = ptr(popup + off["CraftingHubPopupUIInstance.viewModel"])
            if (name(component) != "CraftingHubUIComponent" or name(vmc) != "CraftingHubPopupUIViewModelComponent"
                    or name(handle) != "MMMLUIHandle" or name(vm) != "MMMLUIViewModel`2"
                    or ptr(popup + off["CraftingHubPopupUIInstance.base_handle"]) != handle
                    or ptr(vmc + off["CraftingHubPopupUIViewModelComponent.handle"]) != handle
                    or ptr(vmc + off["CraftingHubPopupUIViewModelComponent.component"]) != component
                    or ptr(handle + off["MMMLUIHandle.viewModel"]) != vm
                    or u8(handle + off["MMMLUIHandle.active"]) != 1):
                return None
            hubs = [obj for obj, nm in instances if nm == "CraftingHubUIInstance"]
            if len(hubs) > 1 or any(ptr(obj + off["CraftingHubUIInstance.component"]) != component for obj in hubs):
                return None
            root = ptr(handle + off["MMMLUIHandle.root"])
            root_id = u32(handle + off["MMMLUIHandle.root_id"])
            service = ptr(handle + off["MMMLUIHandle.service"])
            nullable = handle + off["MMMLUIHandle.window_id"]
            if name(root) != "XForest" or name(service) != "MMMLService" or u8(nullable) != 1:
                return None
            window_id = u32(nullable + 4)
            windows = ptr(service + off["MMMLService.windows"])
            count = u32(windows + off["MMMLWindows.count"])
            keys = ptr(windows + off["MMMLWindows.keys"])
            values = ptr(windows + off["MMMLWindows.values"])
            if (not 0 < count <= 128 or
                    any((u32(arr + off["Il2CppArray.max_length"]) or 0) < count for arr in (keys, values))):
                return None
            matches = []
            for i in range(count):
                key = u32(keys + off["Il2CppArray.vector"] + 4*i)
                obj = ptr(values + off["Il2CppArray.vector"] + 8*i)
                if key == window_id:
                    matches.append(obj)
            if len(matches) != 1:
                return None
            window = matches[0]
            scope = ptr(window + off["UnityMMMLWindow.scope"])
            if (name(window) != "UnityMMMLWindow" or name(scope) != "UIResourceScope"
                    or u8(window + off["UnityMMMLWindow.closing"]) != 0
                    or u8(scope + off["UIResourceScope.isDestroyed"]) != 0
                    or ptr(window + off["UnityMMMLWindow.root"]) != root
                    or u32(window + off["UnityMMMLWindow.root_id"]) != root_id
                    or u32(window + off["UnityMMMLWindow.id"]) != window_id):
                return None
            keeper = ptr(component + off["CraftingHubUIComponent.keeper"])
            if name(keeper) != "CraftingHubUIKeeper":
                return None
            category = u32(keeper + off["CraftingHubUIKeeper.currentTopCategory"])
            if type(category) is not int or category not in CRAFT_CAT_VALID:
                return None
            if not snapshot.validate():
                return None
            if (resolve_klass(h, self._ga, self._rva["UIAPI"]) != api
                    or any(name(addr) != nm for addr, nm in named.items())):
                return None
            return category, (popup, component, keeper, vmc, handle)
        except (OSError, ValueError, TypeError, KeyError):
            return None

    def _players_for_read(self, state_names: list[str], *, force: bool = False) -> tuple[list[str], int]:
        now = time.perf_counter()
        if state_names and not force:
            if now < self._next_players and self._cached_players[0]:
                return self._cached_players
            self._cached_players = self._names_from_players()
            self._next_players = now + _PLAYERS_THROTTLE_S
            return self._cached_players
        self._cached_players = self._names_from_players()
        if force:
            self._next_players = now + _PLAYERS_THROTTLE_S
        return self._cached_players

    def read_facility_ui(self, *, diagnostics: dict | None = None) -> dict[str, Any] | None:
        return self._read_mmml_window('facility',diagnostics=diagnostics)

    def read_craft_render(self, *, diagnostics: dict | None = None) -> dict[str, Any] | None:
        return self._read_mmml_window('craft_render',diagnostics=diagnostics)

    def read_mmml_ui(self, profile: str, *, diagnostics: dict | None = None) -> dict[str, Any] | None:
        return self._read_mmml_window('facility',diagnostics=diagnostics,profile=profile)

    def read_skill_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('skill',diagnostics=diagnostics,size=(width,height))

    def read_item_card_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('item_card',diagnostics=diagnostics,size=(width,height))

    def read_ingredient_guide_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('ingredient_guide',diagnostics=diagnostics,size=(width,height))

    def read_inventory_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('inventory',diagnostics=diagnostics,size=(width,height))

    def read_task_state(self, profile, *, diagnostics=None):
        if profile not in {"fishing", "parttime", "noticeboard"}:
            raise ValueError("unknown life task profile")
        return self._read_mmml_window("task_state", profile=profile, diagnostics=diagnostics)

    def read_fishing_state(self, width=None, height=None, *, inventory=False, diagnostics=None):
        return self._read_mmml_window('fishing', size=(width, height) if width is not None else None,
                                      inventory=inventory, diagnostics=diagnostics)

    def read_mmml_windows(self,*,diagnostics=None):
        return self._read_mmml_window('windows',diagnostics=diagnostics)

    def read_stop_ui(self,*,diagnostics=None):
        return self._read_mmml_window('stop',diagnostics=diagnostics)

    def read_network_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('network',diagnostics=diagnostics,size=(width,height))

    def read_popup_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('popup',diagnostics=diagnostics,size=(width,height))

    def read_overlay_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('overlay',diagnostics=diagnostics,size=(width,height))

    def read_cash_shop_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('cash_shop',diagnostics=diagnostics,size=(width,height))

    def read_currency_wallet_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('currency_wallet',diagnostics=diagnostics,size=(width,height))

    def read_quick_navigator_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('quick_navigator',diagnostics=diagnostics,size=(width,height))

    def read_dialogue_ui(self,*,diagnostics=None):
        return self._read_mmml_window('dialogue',diagnostics=diagnostics)

    def read_repair_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('repair',diagnostics=diagnostics,size=(width,height))

    def read_repair_intro_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('repair',diagnostics=diagnostics,size=(width,height),intro=True)

    def read_npc_goodbye_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('repair',diagnostics=diagnostics,size=(width,height),intro=True,goodbye=True)

    def read_attendance_intro_ui(self,width,height,*,diagnostics=None,evidence=None):
        return self._read_mmml_window('repair',diagnostics=diagnostics,size=(width,height),intro=True,attendance_intro=True,evidence=evidence)

    def read_attendance_skip_ui(self,width,height,*,diagnostics=None,evidence=None):
        return self._read_mmml_window('repair',diagnostics=diagnostics,size=(width,height),attendance_skip=True,evidence=evidence)

    def read_repair_all_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('repair',diagnostics=diagnostics,size=(width,height),all_equipment=True)

    def read_hud_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('hud',diagnostics=diagnostics,size=(width,height))

    def read_map_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('map',diagnostics=diagnostics,size=(width,height))

    def read_map_npc_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('map_npc',diagnostics=diagnostics,size=(width,height))

    def read_map_marker_ui(self,width,height,*,npc,diagnostics=None,pan=False):
        return self._read_mmml_window('map_marker',diagnostics=diagnostics,size=(width,height),npc=npc,pan=pan)

    def read_map_place_ui(self,width,height,*,place,diagnostics=None,pan=False):
        return self._read_mmml_window('map_place',diagnostics=diagnostics,size=(width,height),place=place,pan=pan)

    def read_hud_map_ui(self,width,height,*,diagnostics=None):
        return self._read_mmml_window('hud_map',diagnostics=diagnostics,size=(width,height))

    def _read_mmml_window(self, kind, *, diagnostics, size=None, profile=None, **options):
        from mm_assist.memory.il2cpp import ui_memory_read_request, ui_memory_read_slot
        deadline = time.perf_counter() + 0.25

        with ExitStack() as locks:
            locks.enter_context(ui_memory_read_request())
            if not self._read_gate.acquire(timeout=max(0.0, deadline-time.perf_counter())):
                if diagnostics is not None:diagnostics.update(error='reader_busy')
                return None
            locks.callback(self._read_gate.release)
            acquired = locks.enter_context(ui_memory_read_slot(timeout_s=max(0.0, deadline-time.perf_counter())))
            if not acquired:
                if diagnostics is not None:diagnostics.update(error='heap_read_busy')
                return None
            try:
                if not all((self._h,self._pid,self._ga)) and not self._ensure():
                    if diagnostics is not None:diagnostics.update(error=self.last_error or 'attach')
                    return None
                binding=(self._h,self._pid,self._ga,self._native_epoch)
                before=read_identity(self._h,self._pid)
                if binding!=(self._h,self._pid,self._ga,self._native_epoch) or find_game_pid()!=self._pid:
                    if diagnostics is not None:diagnostics.update(error='selected_process_changed')
                    return None
                metadata=None
                visible={'map_npc','windows','stop','overlay','cash_shop','currency_wallet','quick_navigator','ingredient_guide'}
                if size is not None or kind in visible:
                    from mm_assist.memory.readers.button_hits import load_config
                    if size is not None and before.get('build_id') not in load_config()['world_geometry_builds']:
                        if diagnostics is not None:diagnostics.update(error='unsupported_geometry_build')
                        return None
                    if kind in visible and before.get('build_id') not in load_config()['mmml_visibility_builds']:
                        if diagnostics is not None:diagnostics.update(error='unsupported_visibility_build')
                        return None
                if kind in {'map_marker','map_place'}:
                    field='npc' if kind=='map_marker' else 'place'
                    if options[field] is None:kind='map';options={}
                    elif options.pop('pan',False):options['pan']=True
                module,function=_UI_READERS[kind]
                native=getattr(import_module('mm_assist.memory.readers.'+module),function)
                if kind.startswith('map'):
                    _,stacking=self._names_from_players()
                    identity=self._active_map_listener(stacking)
                    if identity is None:
                        if diagnostics is not None:diagnostics.update(error='map_listener_unavailable')
                        return None
                    fact=native(self._h,self._ga,self._rva['UIAPI'],*size,
                        stacking=stacking,map_identity=identity,offsets=self._off,diagnostics=diagnostics,**options)
                    if self._active_map_listener(stacking)!=identity:
                        if diagnostics is not None:diagnostics.update(error='map_listener_changed')
                        return None
                elif kind in {'hud','hud_map'}:
                    from mm_assist.memory.readers.ui_tree import load_priority,default_priority_path
                    key=(binding,before)
                    metadata=dict(self._hud_metadata) if self._hud_owner==key else {}
                    fact=native(self._h,self._ga,load_priority(default_priority_path())['FrameworkSingleton'],*size,
                        diagnostics=diagnostics,metadata=metadata)
                elif kind=='dialogue':
                    from mm_assist.memory.readers.scene import load_config as scene_config
                    fact=native(self._h,self._ga,scene_config()['typeinfo_rva']['FrameworkSingleton'],
                        self._rva['UIAPI'],diagnostics=diagnostics)
                else:
                    if kind=='repair':
                        from mm_assist.memory.readers.scene import load_config as scene_config
                        options={'framework_rva':scene_config()['typeinfo_rva']['FrameworkSingleton'],
                                 'presentation_rva':self._rva['PresentationSingleton'],**options}
                        if options.get('evidence') is None:options.pop('evidence',None)
                    elif kind in {'task_state', 'fishing'}:
                        from mm_assist.memory.readers.ui_tree import load_priority, default_priority_path
                        options['framework_rva'] = load_priority(default_priority_path())['FrameworkSingleton']
                        if kind == 'task_state':options['_profile'] = profile
                    elif kind in {'overlay','cash_shop','currency_wallet','quick_navigator'}:
                        options['presentation_rva']=self._rva['PresentationSingleton']
                    elif profile:options['_profile']=profile
                    fact=native(self._h,self._ga,self._rva['UIAPI'],*(size or ()),diagnostics=diagnostics,**options)
                if fact is None:return None
                if (binding!=(self._h,self._pid,self._ga,self._native_epoch)
                        or read_identity(self._h,self._pid)!=before
                        or find_game_pid()!=self._pid):
                    if diagnostics is not None:diagnostics.update(error='process_binding_changed')
                    return None
                with self._lock:
                    if binding!=(self._h,self._pid,self._ga,self._native_epoch):return None
                    if metadata is not None:self._hud_owner=key;self._hud_metadata=metadata
                    return {**fact, 'game_pid': self._pid, 'process_identity': before}
            except OSError as exc:
                self.last_error=str(exc)
                if diagnostics is not None:diagnostics.update(error=str(exc))
                return None
    def read(self, *, force: bool = False) -> UiStackSnap:

        gate = getattr(self, "_read_gate", None)
        if gate is None:
            gate = self._read_gate = threading.RLock()
        t_gate = time.perf_counter()
        gate.acquire()
        lock_wait_ms = (time.perf_counter() - t_gate) * 1000.0
        try:
            binding = (self._h, self._pid, self._ga)
            before = read_identity(self._h, self._pid) if self._h and self._pid else None


            snap = self._read_current(force=force,
                verified_binding=binding if before is not None and all(binding) else None)
            if self._h and self._pid:
                after = read_identity(self._h, self._pid)
                if before is not None and before != after:
                    self.close()
                    return UiStackSnap(error='process_binding_changed', sampled_ts=time.time())
                snap.process_identity = after
            timing = dict(self.last_timing)
            timing["lock_wait_ms"] = round(lock_wait_ms, 1)
            timing["total_ms"] = round((time.perf_counter() - t_gate) * 1000.0, 1)
            self.last_timing = timing
            snap.cost_ms = timing
            if lock_wait_ms >= 50.0 or float(timing.get("inner_ms") or 0.0) >= 200.0:
                log.info(
                    "ui_stack_timing wait=%.1f ensure=%.1f stacks=%.1f state=%.1f "
                    "players=%.1f rescan=%.1f inner=%.1f total=%.1f force=%s cached=%s",
                    lock_wait_ms,
                    float(timing.get("ensure_ms") or 0.0),
                    float(timing.get("ensure_stacks_ms") or 0.0),
                    float(timing.get("state_ms") or 0.0),
                    float(timing.get("players_ms") or 0.0),
                    float(timing.get("overlay_rescan_ms") or 0.0),
                    float(timing.get("inner_ms") or 0.0),
                    float(timing.get("total_ms") or 0.0),
                    int(bool(force)),
                    int(timing.get("cached") or 0),
                )
            return snap
        except OSError as exc:
            self.close()
            self.last_error = str(exc)
            return UiStackSnap(error=str(exc), sampled_ts=time.time())
        finally:
            gate.release()

    def _read_current(self, *, force: bool = False, verified_binding=None) -> UiStackSnap:
        t0 = time.perf_counter()
        timing: dict[str, float] = {"cached": 0.0}
        if verified_binding is not None and verified_binding != (self._h, self._pid, self._ga):
            return UiStackSnap(error='process_binding_changed', sampled_ts=time.time())
        if verified_binding is None and not self._ensure():
            timing["ensure_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
            timing["inner_ms"] = timing["ensure_ms"]
            self.last_timing = timing
            return UiStackSnap(
                line="—",
                error=self.last_error or "ensure_failed",
                ready=False,
                sampled_ts=time.time(),
                cost_ms=timing,
            )
        t1 = time.perf_counter()
        timing["ensure_ms"] = round((t1 - t0) * 1000.0, 1)
        now = t1
        if (
            not force
            and self._last_snap
            and self._last_snap.ready
            and self._last_snap.names
            and not self._last_snap.error
            and (now - self._last_read_ts) < _LINE_CACHE_S
        ):
            timing["cached"] = 1.0
            timing["inner_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
            self.last_timing = timing
            return self._last_snap
        sampled_ts = time.time()
        assert self._h is not None and self._ga is not None
        if not self._ensure_state_stacks():
            timing['ensure_stacks_ms']=round((time.perf_counter()-t1)*1000,1)
            timing['inner_ms']=round((time.perf_counter()-t0)*1000,1)
            self.last_timing=timing
            self._last_snap=UiStackSnap(error=self.last_error or 'current_stacks_unready',sampled_ts=sampled_ts,cost_ms=timing)
            self._last_read_ts=now
            return self._last_snap
        t2 = time.perf_counter()
        timing["ensure_stacks_ms"] = round((t2 - t1) * 1000.0, 1)
        with self._lock:
            has_stacks = bool(self._state_stacks)
        packed = self._names_from_state_lists() if has_stacks else ([], None)
        if isinstance(packed, tuple) and len(packed) == 2:
            state_names, craft_cat = packed
        else:
            state_names, craft_cat = list(packed or []), None
        t3 = time.perf_counter()
        timing["state_ms"] = round((t3 - t2) * 1000.0, 1)
        player_names, stacking = self._players_for_read(state_names, force=force)
        t4 = time.perf_counter()
        timing["players_ms"] = round((t4 - t3) * 1000.0, 1)
        names = state_names + [n for n in player_names if n not in state_names]


        map_identity = (self._active_map_listener(stacking)
                        if set(names) <= MAP_LISTENER_COMPANIONS else None)
        if map_identity and "MapUIInstance" not in names:
            names.append("MapUIInstance")

        if names:
            with self._lock:
                self._empty_streak = 0
            line = format_stack_line(names, self._labels)
            if self._last_snap and self._last_snap.ready and line == self._last_snap.line:
                line = self._last_snap.line
            self.last_error = None
            profile = self._active_profile(stacking) if "NewProfileUIInstance" in names else None
            craft = self._active_craft(stacking) if "CraftingHubPopupUIInstance" in names else None
            snap = UiStackSnap(
                names=names,
                line=line,
                n=len(names),
                stacking=stacking,
                ready=True,
                craft_category=craft_cat,
                craft_current_category=craft[0] if craft else None,
                craft_identity=craft[1] if craft else None,
                profile_category=profile[0] if profile else None,
                profile_identity=profile[1] if profile else None,
                map_identity=map_identity,
                map_view=self._active_map_view(stacking, map_identity) if map_identity else None,
                sampled_ts=sampled_ts,
                empty_confirmed=False,
            )
        else:
            with self._lock:
                self._empty_streak+=1
                confirmed=self._empty_streak>=2
            snap=UiStackSnap(names=[],line=format_stack_line([],self._labels) if confirmed else '—',
                             error='' if confirmed else 'stack_names_empty',stacking=stacking,ready=confirmed,
                             sampled_ts=sampled_ts,empty_confirmed=confirmed)
        self._last_snap = snap
        self._last_read_ts = now
        self._emit_stack_log(
            snap, state_names=state_names, player_names=player_names
        )
        timing["inner_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        self.last_timing = timing
        snap.cost_ms = timing
        return snap

    def _emit_stack_log(
        self,
        snap: UiStackSnap,
        *,
        state_names: list[str],
        player_names: list[str],
    ) -> None:
        with self._lock:
            nbind = len(self._state_stacks)
        key = (tuple(snap.names), snap.ready, str(snap.error or ""), nbind)
        if key == getattr(self, "_log_key", None):
            return
        self._log_key = key
        log.info(
            "ui_stack ready=%s err=%s bind=%s names=%s state=%s players=%s",
            snap.ready,
            snap.error or "-",
            nbind,
            ",".join(snap.names) or "-",
            ",".join(state_names) or "-",
            ",".join(player_names) or "-",
        )
