
from __future__ import annotations

from mm_assist.memory.readers.ui_stack import native_sample_age_valid

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from mm_assist.config import AppConfig
from mm_assist.perception.game_frame import GameFrame, ensure_game_frame
from mm_assist.memory.readers.scene import (
    Il2CppSceneReader,
    MemSceneInfo,
    default_path as scene_mem_path,
    is_repair_ui_open,
    resolve_menu_subdivide_detail,
)
from mm_assist.memory.readers.mem_position import MemPositionReader, default_path as mem_pos_path
from mm_assist.platform.window import WindowInfo
from mm_assist.memory.readers.game_phase import GamePhaseReader, PHASE_LABELS

log = logging.getLogger(__name__)

UiKind = Literal[
    "hud",
    "combat",
    "map_continent",
    "map_region",
    "map_town",
    "npc_card",
    "traveling",
    "dialog",
    "repair",
    "inventory",
    "menu",
    "quest",
    "chat",
    "unknown",
]


UI_LABELS: dict[str, str] = {
    "hud": "非战斗",
    "combat": "战斗",
    "map_continent": "总地图",
    "map_region": "地图",
    "map_town": "地图·城镇",
    "npc_card": "NPC卡片",
    "traveling": "行进中",
    "dialog": "对话",
    "repair": "修理",
    "inventory": "物品",
    "menu": "菜单",
    "quest": "任务",
    "chat": "聊天",
    "unknown": "未知",
}

UI_DETAIL_LABELS: dict[str, str] = {
    "map_continent": "大陆",
    "map_region": "地区",
    "map_town": "城镇",
    "npc_card": "前往卡",
    "traveling": "自动移动",
    "dialog": "NPC对话",
    "repair": "修理面板",
    "hud": "主界面",
    "combat": "战斗中",
    "inventory": "背包",
    "menu": "系统菜单",
    "quest": "任务簿",
    "chat": "聊天",
    "unknown": "",
}

MAP_LEVEL_LABELS: dict[str, str] = {
    "continent": "大陆",
    "region": "地区",
    "town": "城镇",
    "unknown": "—",
}

MEM_STATUS_LABELS: dict[str, str] = {
    "ok": "正常",
    "pending": "等待",
    "resolving": "首次定位中…",
    "cache_miss": "首次定位中…",
    "addr_not_locked": "未锁定（可跑 probe）",
    "xy_zero": "读数无效",
    "pid_changed_rescan": "进程已变，重定位中",
    "process_not_found": "无游戏进程",
    "gameassembly_not_found": "未找到 GameAssembly",
    "typeinfo_uninitialized": "TypeInfo 未就绪（进场景后再试）",
    "instance_not_found": "未找到坐标组件",
    "read_failed": "读取失败",
    "il2cpp_and_fixed_failed": "IL2CPP/回退均失败",
    "il2cpp_failed": "IL2CPP 读坐标失败",
    "value_out_of_range": "数值异常",
    "open_failed": "无法打开进程",
    "client_build_unregistered": "版本待驗證",
    "configuration_changed": "讀取配置已變更，請核對版本",
    "client_session_changed": "讀取配置已變更，請重開狀態欄",
    "client_build_hashing": "正在核對遊戲版本…",
    "closed": "已关闭",
}

MEM_SOURCE_LABELS: dict[str, str] = {
    "map_component": "地图坐标",
    "transform_xz": "Transform·XZ",
    "inaccurate": "粗定位±1m",
    "il2cpp_comp": "IL2CPP",
    "il2cpp_sc": "IL2CPP",
    "fixed": "固定地址",
}

CHANNEL_REGIONS_REL = Path("maps/channel_regions.json")


def channel_regions_path(knowledge_root: Path | None = None) -> Path:
    if knowledge_root is None:
        return Path.cwd() / "knowledge" / CHANNEL_REGIONS_REL
    return Path(knowledge_root) / CHANNEL_REGIONS_REL


def load_channel_regions(path: Path | None = None) -> dict[str, str]:
    """返回 channel_sheet_id(str) -> 中文地区名。"""
    p = path or channel_regions_path()
    if not p.is_file():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    regions = raw.get("regions") or {}
    out: dict[str, str] = {}
    for k, v in regions.items():
        if isinstance(v, dict):
            name = str(v.get("name") or "").strip()
        else:
            name = str(v or "").strip()
        if name:
            out[str(k)] = name
    return out


def resolve_geo_name(
    channel_sheet_id: int | None,
    *,
    in_dungeon: bool | None = None,
    regions: dict[str, str] | None = None,
    display_name: str = "",
) -> str:
    """地理主文案：权威 DisplayName 优先；地下城未知名 → 地下城；站桩表仅兜底。"""
    name = (display_name or "").strip()
    if name:
        return name
    table = regions if regions is not None else load_channel_regions()
    if channel_sheet_id is not None:
        pinned = table.get(str(int(channel_sheet_id)))
        if pinned:
            return pinned
    if in_dungeon:
        return "地下城"
    return "未知"


def _from_mem_scene(
    ms: MemSceneInfo | None,
    *,
    regions: dict[str, str] | None = None,
) -> tuple[UiKind, str, str, str, str, str]:
    """界面 / 地图层 / 地区：业务主标签 + 权威 DisplayName。

    栈就绪时按类名分流。未就绪不把空栈当主界面。
    """
    if ms is None:
        return "unknown", "内存定位中", "unknown", "定位中…", "", ""

    from mm_assist.memory.readers.ui_stack import stack_inv, stack_kind

    detail = ""
    hub = getattr(ms, "craft_hub_category", None)
    dlg = _mem_flag(ms, "dialog_active", "dialog_active")
    names = list(getattr(ms, "ui_stack_names", ()) or ())
    ready = bool(getattr(ms, "ui_stack_ready", False))
    inv = stack_inv(names) if ready else None
    menu = _mem_flag(ms, "menu_open", "menu_open")
    map_on = _mem_flag(ms, "map_open", "map_open")
    kind = stack_kind(
        names,
        ready=ready,
        empty_ok=bool(getattr(ms, "ui_stack_empty_ok", False)),
    )

    if kind == "dialog" or (kind is None and dlg is True):
        ui: UiKind = "dialog"
        mem_ui = UI_LABELS["dialog"]
    elif kind == "inventory" or (kind is None and inv is True):
        ui = "inventory"
        mem_ui = UI_LABELS["inventory"]
    elif kind == "main":
        ui = "hud"
        mem_ui = UI_LABELS["hud"]
        if getattr(ms, "changing_channel", False):
            detail = "换频中"
    elif kind == "map" or (kind is None and menu is True and map_on is True):
        mt = getattr(ms, "map_type", None)
        if mt == 1:
            ui = "map_continent"
        elif mt == 2:
            ui = "map_town"
        else:
            ui = "map_region"
        mem_ui = UI_LABELS[ui]
        detail = UI_DETAIL_LABELS.get(ui, "") or ""
    elif kind == "overlay":
        ui = "unknown"
        mem_ui = "未知"
    elif kind in ("side_nav", "life_skill", "profile", "craft_hub", "repair") or (
        kind is None and menu is True
    ):
        ui = "menu"
        mem_ui = UI_LABELS["menu"]
        detail = resolve_menu_subdivide_detail(craft_hub_category=hub)
    else:
        ui = "unknown"
        mem_ui = "未知"

    lv = "unknown"
    if ui.startswith("map_") or map_on is True:
        mt = getattr(ms, "map_type", None)
        if mt == 1:
            lv = "continent"
        elif mt == 2:
            lv = "town"
        else:
            lv = "region"

    mem_geo = ms.geo_hint or ""
    geo = resolve_geo_name(
        ms.channel_sheet_id,
        in_dungeon=ms.in_dungeon,
        regions=regions,
        display_name=ms.display_name,
    )
    return ui, detail, lv, geo, mem_ui, mem_geo


def _mem_flag(ms: Any, *names: str) -> bool | None:
    for name in names:
        v = getattr(ms, name, None)
        if v is not None:
            return bool(v)
    return None


def format_ui_params(
    ms: MemSceneInfo | None,
    icons: Any | None = None,
    action: Any | None = None,
    menu_nav: str | None = None,
) -> str:
    """先核栈就绪，再显示独立停止态；菜单/设施不把行动中的1改为0。"""
    from mm_assist.perception.ui_fine import HudActionSummary

    if ms is None:
        return "—"
    _ = icons
    _ = menu_nav
    if not bool(getattr(ms, "ui_stack_ready", False)):
        return "—"
    stop = None
    if action is not None and isinstance(action, HudActionSummary):
        stop = getattr(action, "stop_visible", None)
    if stop is True:
        return "stp=1"
    return "stp=0" if stop is False else "stp=?"


STACK_REUSE_MAX_S = 1.5
STACK_REUSE_MAX_TICKS = 2
STOP_SAMPLE_MAX_AGE_S = 2.5


def apply_stack_bits(ms: MemSceneInfo, snap: Any) -> None:
    """用 UI 栈覆盖 menu/dlg。未 ready 则两位为 None。"""
    from mm_assist.memory.readers.ui_stack import left_main_hud, stack_dlg

    names = [str(n) for n in list(getattr(snap, "names", None) or [])]
    ready = bool(getattr(snap, "ready", False)) and not getattr(snap, "error", "")
    ms.ui_stack_names = tuple(names)
    ms.ui_stack_ready = ready
    ms.ui_stack_error = str(getattr(snap, "error", "") or "")
    ms.memory_process = dict(getattr(snap, 'process_identity', {}) or {})
    ms.ui_stack_empty_ok = bool(getattr(snap, "empty_confirmed", False))

    ms.profile_category = None
    ms.profile_identity = None
    ms.craft_current_category = None
    ms.craft_identity = None
    ms.map_identity = None
    ms.map_view = None
    ms.mmml_view = None
    try:
        ms.ui_stack_ts = float(getattr(snap, "sampled_ts", 0.0) or 0.0)
    except (TypeError, ValueError):
        ms.ui_stack_ts = 0.0
    if not ready:
        ms.menu_open = None
        ms.dialog_active = None
        return
    if not ms.ui_stack_error and ms.ui_stack_ts > 0:
        ms.profile_category = getattr(snap, "profile_category", None)
        ms.profile_identity = getattr(snap, "profile_identity", None)
        ms.craft_current_category = getattr(snap, "craft_current_category", None)
        ms.craft_identity = getattr(snap, "craft_identity", None)
        ms.map_identity = getattr(snap, "map_identity", None)
        ms.map_view = getattr(snap, "map_view", None)
        ms.mmml_view = getattr(snap, "mmml_view", None)
    ms.menu_open = bool(left_main_hud(names))
    ms.dialog_active = stack_dlg(names)
    cat = getattr(snap, "craft_category", None)
    if cat in (0, 1, 2, 3):
        ms.craft_hub_category = int(cat)


_LIFE_SKILL_NAV_LABELS = frozenset(
    {
        "伐木",
        "采矿",
        "药草",
        "剪羊毛",
        "收割",
        "锄地",
        "昆虫采集",
        "钓鱼",
    }
)
_PROFILE_NAV_LABELS = frozenset({"角色界面", "角色", "人物界面", "人物"})


def _nav_labels(menu_nav: str | None) -> list[str]:
    s = str(menu_nav or "").strip()
    if not s:
        return []
    if s.startswith("nav="):
        s = s[4:]
    return [p.strip() for p in s.split(",") if p.strip()]


def _relation_combat_hud(
    ms: MemSceneInfo | None,
    ui: str,
    icons: Any | None = None,
) -> bool | None:
    """主界面战斗态：True=战斗界面 / False=非战斗界面 / None=未知。"""
    from mm_assist.perception.ui_fine import HudIconSummary, format_ui_combat_from_icons

    if ui == "combat":
        return True
    if icons is not None and isinstance(icons, HudIconSummary):
        cbt = format_ui_combat_from_icons(icons)
        if cbt == "cbt=1":
            return True
        if cbt == "cbt=0":
            return False
    if ms is not None:
        if ms.combat_mode_ui is True:
            return True
        if ms.combat_mode_ui is False:
            return False
    return None


def format_ui_relation(
    ms: MemSceneInfo | None,
    ui: str,
    detail: str = "",
    *,
    icons: Any | None = None,
    menu_nav: str | None = None,
) -> str:
    """顶部「界面」行人话主态。与 format_node_zh 同一套中文。"""
    from mm_assist.life_plan.node_inspect import format_node_zh
    from mm_assist.memory.readers.ui_stack import stack_node

    if ms is not None and ms.ui_stack_error:
        return "未知"

    detail_s = str(detail or "")
    nav = _nav_labels(menu_nav)
    sn = ""
    if ms is not None:
        sn = stack_node(
            list(getattr(ms, "ui_stack_names", ()) or ()),
            ready=bool(getattr(ms, "ui_stack_ready", False)),
            empty_ok=bool(getattr(ms, "ui_stack_empty_ok", False)),
        )
    if sn:
        if sn == "map" or sn == "map_dunbarton" or str(sn).startswith("map"):
            return "地图"
        if sn == "overlay":
            if any(x in _LIFE_SKILL_NAV_LABELS for x in nav):
                return "角色-生活技能"
            if any(x in _PROFILE_NAV_LABELS for x in nav):
                return "角色"
            return "离开主界面"
        if sn == "main_hud":
            combat = _relation_combat_hud(ms, ui, icons)
            if combat is True or ui == "combat":
                return "主界面战斗"
            return "主界面非战斗"
        zh = format_node_zh(sn)
        if zh and zh not in {"?", "—"}:
            return zh

    if ms is not None:
        if ms.dialog_active:
            return "对话"
        names = list(getattr(ms, "ui_stack_names", ()) or ())
        from mm_assist.memory.readers.ui_stack import stack_inv

        if stack_inv(names):
            return "背包"
        mapish = _mem_flag(ms, "map_open", "map_open") is True or str(ui).startswith(
            "map_"
        )
        if mapish:
            return "地图"
        if any(x in _LIFE_SKILL_NAV_LABELS for x in nav):
            return "角色-生活技能"
        if ms.profile_open is True or any(x in _PROFILE_NAV_LABELS for x in nav):
            return "角色"
        hub = ms.craft_hub_category
        if hub in (1, 2, 3) or detail_s.startswith("craft_hub:"):
            return "制作"
        if ui == "repair" or is_repair_ui_open(
            repair_list_active=ms.repair_list_active,
            repair_modal_open=ms.repair_modal_open,
        ):
            return "修理界面"
        if ms.menu_open is True:
            return "菜单"
        if ms.menu_open is False or ui in ("hud", "combat"):
            combat = _relation_combat_hud(ms, ui, icons)
            if combat is True or ui == "combat":
                return "主界面战斗"
            return "主界面非战斗"

    if ui == "dialog":
        return "对话"
    if ui == "inventory":
        return "背包"
    if str(ui).startswith("map_"):
        return "地图"
    if any(x in _LIFE_SKILL_NAV_LABELS for x in nav):
        return "角色-生活技能"
    if any(x in _PROFILE_NAV_LABELS for x in nav):
        return "角色"
    if ui == "repair":
        return "修理界面"
    if ui == "menu":
        return "菜单"
    if detail_s.startswith("craft_hub:"):
        return "制作"
    if ui == "combat":
        return "主界面战斗"
    if ui == "hud":
        combat = _relation_combat_hud(ms, ui, icons)
        return "主界面战斗" if combat is True else "主界面非战斗"
    if ui == "quest":
        return "任务界面"
    if ui == "chat":
        return "聊天"
    if ui == "traveling":
        return "行进中"
    if ui == "npc_card":
        return "NPC卡片"
    return UI_LABELS.get(ui, ui or "未知")


def classify_ui_mode(ms: MemSceneInfo | None, *, regions: dict[str, str] | None = None) -> tuple[UiKind, str, str, str, str, str, str]:
    result = _from_mem_scene(ms, regions=regions)
    return (*result, "mem" if result[0] != "unknown" else "unknown")


@dataclass
class SceneSnapshot:
    game_phase: str = ''
    game_process: dict = field(default_factory=dict)
    ui: UiKind = "unknown"
    ui_detail: str = ""
    ui_source: str = ""
    ui_params: str = ""
    ui_stack: str = ""
    ui_relation: str = ""
    ui_fine: str = ""
    map_level: str = "unknown"
    geo: str = "未知"
    in_dunbarton_town: bool | None = None
    mem_xy: tuple[float, float] | None = None
    mem_addr: str = ""
    mem_status: str = "pending"
    memory_diagnostic: dict = field(default_factory=dict)
    stop_diagnostic: dict = field(default_factory=dict)
    mem_source: str = ""
    mem_ui: str = ""
    mem_geo: str = ""
    pixel_hints: list[str] = field(default_factory=list)
    ocr_ms: float = 0.0
    mem_ms: float = 0.0
    total_ms: float = 0.0
    ts: float = 0.0
    blob_sample: str = ""

    @property
    def ui_label(self) -> str:
        return UI_LABELS.get(self.ui, self.ui)

    @property
    def map_level_label(self) -> str:
        return MAP_LEVEL_LABELS.get(self.map_level, self.map_level)

    @property
    def mem_status_label(self) -> str:
        if self.mem_status.startswith("open_failed:"):
            reason = self.mem_status.removeprefix("open_failed:")
            return MEM_STATUS_LABELS.get(reason, MEM_STATUS_LABELS["open_failed"])
        return MEM_STATUS_LABELS.get(self.mem_status, self.mem_status)

    @property
    def mem_source_label(self) -> str:
        return MEM_SOURCE_LABELS.get(self.mem_source, self.mem_source or "—")

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["ui_label"] = self.ui_label
        d["mem_status_label"] = self.mem_status_label
        return d


class SceneMonitor:
    """只读内存场景状态。"""

    def __init__(
        self,
        cfg: AppConfig,
        frame: GameFrame | None = None,
        *,
        mem_path: Path | None = None,
        icon_refresh_s: float | None = None,
        action_refresh_s: float | None = None,
    ) -> None:
        import os
        import threading

        self.cfg = cfg
        self.frame = frame
        root = Path(cfg.resolve(cfg.paths.knowledge))
        self._mem = MemPositionReader(mem_path or mem_pos_path(root))
        self._scene_mem = Il2CppSceneReader(scene_mem_path(root))
        self._regions = load_channel_regions(channel_regions_path(root))
        self.last: SceneSnapshot | None = None

        self.last_ms: MemSceneInfo | None = None

        if icon_refresh_s is None:
            try:
                icon_refresh_s = float(os.environ.get("MM_UI_FINE_ICON_S", "0.5"))
            except ValueError:
                icon_refresh_s = 0.5
        self._icon_refresh_s = max(0.2, float(icon_refresh_s))

        if action_refresh_s is None:
            try:
                action_refresh_s = float(os.environ.get("MM_UI_FINE_ACTION_S", "0.5"))
            except ValueError:
                action_refresh_s = 0.5
        self._action_refresh_s = max(0.2, float(action_refresh_s))
        self._icon_reader = None
        self._icon_summary = None
        self._icon_last_ts = 0.0
        self._icon_lock = threading.Lock()
        self._icon_busy = False
        self._icon_client = (1920, 1440)
        self._action_reader = None
        self._action_summary = None
        self._action_last_ts = 0.0
        self._stop_mem: bool | None = None
        self._stop_mem_last_ts = 0.0
        self._stop_identity = None
        self._stop_sampler_busy = False
        self._stop_sampler_target = None
        self._stop_sampler_generation = 0
        self._stop_sampler_closed = False
        self._stop_sampler_wake = threading.Event()
        self._stop_sampler_thread = None

        self._stop_sampler_min_s = min(max(0.35, float(self._action_refresh_s)), STOP_SAMPLE_MAX_AGE_S / 2)
        self._last_win = None

        self._params_menu_open: bool | None = None
        self._params_miss_since = 0.0
        self._stack_reader = None
        self._stack_reuse_started: float | None = None
        self._stack_reuse_n = 0
        self._phase_reader = GamePhaseReader()
        self._phase_token = None
        self._memory_generation = 0

    def warm_load_progress(self) -> tuple[int, int]:
        return self._scene_mem.warm_load_progress()

    def set_warm_progress(self, fn) -> None:
        self._scene_mem.set_warm_progress(fn)

    def close(self) -> None:
        self._phase_reader.close()
        self._close_stop_sampler()
        self._mem.close()
        self._scene_mem.close()
        if self._icon_reader is not None:
            try:
                self._icon_reader.close()
            except Exception:
                pass
            self._icon_reader = None
        if self._stack_reader is not None:
            try:
                self._stack_reader.close()
            except Exception:
                pass
            self._stack_reader = None


    def _refresh_icons(self, *, client_w: int = 1920, client_h: int = 1440) -> None:
        import threading

        self._icon_client = (int(client_w), int(client_h))
        now = time.time()
        with self._icon_lock:
            if self._icon_busy:
                return
            has_icon = self._icon_summary is not None
            if has_icon and (now - self._icon_last_ts) < self._icon_refresh_s:
                return
            self._icon_busy = True
            generation = self._memory_generation
            from mm_assist.memory.readers.hud_icons import Il2CppHudMainIconsReader
            if self._icon_reader is None:
                self._icon_reader = Il2CppHudMainIconsReader()
            reader = self._icon_reader
            cw, ch = self._icon_client

        def _work() -> None:
            try:
                from mm_assist.perception.ui_fine import summarize_hud_icons
                frame = reader.capture(
                    client_w=cw, client_h=ch, need_rect=False, max_wall_s=1.2
                )
                if frame is not None:
                    summary = summarize_hud_icons(frame)
                    with self._icon_lock:
                        if generation == self._memory_generation:
                            self._icon_summary = summary
                            self._icon_last_ts = time.time()
            except Exception as exc:
                log.debug("hud icons refresh: %s", exc)
            finally:
                with self._icon_lock:
                    self._icon_busy = False
                    if generation != self._memory_generation and self._icon_reader is reader:
                        self._icon_reader = None
                if generation != self._memory_generation and reader is not None:
                    reader.close()

        threading.Thread(target=_work, name="hud-icons-bg", daemon=True).start()

    def _maybe_kick_stop_sampler(self, win: WindowInfo | None) -> None:
        import threading
        key = self._stop_sampler_key(win)
        with self._icon_lock:
            if getattr(self, '_stop_sampler_closed', False):
                return
            if key != self._stop_sampler_key(self._stop_sampler_target):
                self._stop_sampler_generation += 1
                self._stop_mem = None
                self._stop_mem_last_ts = 0.
                self._stop_identity = None
                self._stop_sampler_target = win
                self._stop_sampler_wake.set()
            if win is None or self._stop_sampler_busy:
                return
            self._stop_sampler_busy = True

        def work():
            try:
                while True:
                    with self._icon_lock:
                        target = self._stop_sampler_target
                        if self._stop_sampler_closed or target is None:
                            return
                        generation = self._stop_sampler_generation
                        self._stop_sampler_wake.clear()
                        sampled_at = time.time()
                    try:
                        fact = self._sample_stop_native_now(target)
                        self._apply_stop_sample(fact, sampled_at=sampled_at, generation=generation)
                    except Exception as exc:
                        log.debug('native stop sample: %s', exc)
                    self._stop_sampler_wake.wait(self._stop_sampler_min_s)
            finally:
                with self._icon_lock:
                    reader = self._action_reader
                    self._action_reader = None
                    self._stop_sampler_busy = False
                if reader is not None:
                    reader.close()

        self._stop_sampler_thread = threading.Thread(target=work, name='stop-native-bg', daemon=True)
        self._stop_sampler_thread.start()


    @staticmethod
    def _stop_sampler_key(win):
        if win is None:
            return None
        return tuple(getattr(win, name, None) for name in ('hwnd', 'left', 'top', 'width', 'height'))

    def _close_stop_sampler(self) -> None:
        import threading
        with self._icon_lock:
            self._stop_sampler_closed = True
            self._stop_sampler_generation += 1
            self._stop_sampler_target = None
            self._stop_mem = None
            self._stop_mem_last_ts = 0.
            self._stop_identity = None
            self._stop_sampler_wake.set()
            worker = self._stop_sampler_thread
        if worker is not None and worker is not threading.current_thread():
            worker.join(1.)
        with self._icon_lock:
            reader = self._action_reader if not self._stop_sampler_busy else None
            if reader is not None:
                self._action_reader = None
        if reader is not None:
            reader.close()


    def _sample_stop_native_now(self, win: WindowInfo | None) -> dict | None:
        if win is None:
            return None
        from mm_assist.memory.process import pid_from_hwnd
        from mm_assist.memory.readers.hud_action import Il2CppHudActionReader
        from mm_assist.platform.window import refresh_window
        try:
            current = refresh_window(win)
            if current is None or min(current.width, current.height) < 240:
                return None
            pid = pid_from_hwnd(current.hwnd)
            if not pid:
                return None
            if self._action_reader is None:
                self._action_reader = Il2CppHudActionReader()
            fact = self._action_reader.read_stop_state(client_w=current.width, client_h=current.height, max_wall_s=.6)
            if (fact is None or fact.get('game_pid') != pid
                    or self._stop_sampler_key(refresh_window(current)) != self._stop_sampler_key(current)
                    or pid_from_hwnd(current.hwnd) != pid):
                return None
            return fact
        except Exception as exc:
            log.debug('native stop read: %s', exc)
            return None


    def _publish_stop_unlocked(self, process_identity=None) -> None:
        from mm_assist.perception.ui_fine import HudActionSummary
        value, _, stamp = self._current_stop_unlocked(time.time(), process_identity)
        if self._action_summary is None:
            self._action_summary = HudActionSummary()
        self._action_summary.stop_visible = value
        if value is not None:
            self._action_last_ts = stamp


    def _apply_stop_sample(self, fact: dict | None, *, sampled_at=None, generation=None) -> None:
        if not isinstance(fact, dict) or type(fact.get('stop_visible')) is not bool:
            return
        identity = fact.get('process_identity')
        if not isinstance(identity, dict) or not identity.get('verified') or identity.get('pid') != fact.get('game_pid'):
            return
        stamp = time.time() if sampled_at is None else sampled_at
        with self._icon_lock:
            now = time.time()
            if (self._stop_sampler_closed or (generation is not None and generation != self._stop_sampler_generation)
                    or stamp < self._stop_mem_last_ts <= now or not 0 <= now-stamp <= STOP_SAMPLE_MAX_AGE_S):
                return
            self._stop_mem = fact['stop_visible']
            self._stop_mem_last_ts = stamp
            self._stop_identity = dict(identity)
            self._publish_stop_unlocked()


    def _fine_line(self, ms: MemSceneInfo | None) -> str:
        """主栏不展细界面（2026-08-02 收敛）；旁证仅 readonly_ui_fine job。"""
        return ""

    def _kick_scene_warm(self, hwnd: int | None) -> None:
        """params 长期空时后台限时 warm（互斥 pause_resolve）。"""
        import threading

        scene = self._scene_mem
        if (scene._pause_resolve or scene.resolving
                or scene._ui_refreshing or scene._map_rescanning):
            return
        scene._pause_resolve = True

        def _work() -> None:
            try:
                warm, _hits = scene.warm_bundle(hwnd, max_wall_s=4.5, max_regions=0)
                log.info(
                    "scene re-warm status=%s menu=%s err=%s",
                    getattr(warm, "status", None),
                    getattr(warm, "menu_open", None),
                    scene.last_error,
                )
            except Exception as exc:
                log.warning(
                    "scene re-warm fail: %s: %r",
                    type(exc).__name__,
                    exc,
                )
            finally:
                scene._pause_resolve = False
                if scene._cache is None:
                    scene.schedule_resolve(hwnd=hwnd)

        threading.Thread(target=_work, name="scene-rewarm", daemon=True).start()

    def ensure_frame(self, win: WindowInfo | None = None) -> GameFrame:
        if self.frame is None:
            if win is None:
                raise ValueError("SceneMonitor: 首次 tick 需要 WindowInfo")
            self.frame = ensure_game_frame(self.cfg, win)
        else:
            self.frame.refresh()
        return self.frame

    def _params_line(self, ms: MemSceneInfo | None) -> str:
        with self._icon_lock:
            self._publish_stop_unlocked(getattr(ms, 'memory_process', {}))
            icons = self._icon_summary
            action = self._action_summary
        return format_ui_params(ms, icons=icons, action=action)

    def _current_stop_unlocked(self, now: float, process_identity=None):
        identity = process_identity if process_identity is not None else getattr(self.last_ms, 'memory_process', None)
        if (type(self._stop_mem) is bool and 0 <= now-self._stop_mem_last_ts <= STOP_SAMPLE_MAX_AGE_S
                and identity and identity == self._stop_identity):
            return self._stop_mem, 'mem', self._stop_mem_last_ts
        return None, 'none', 0.


    def read_stop_sample(self) -> dict:
        """Read cached stop evidence independently of the slow full watch tick."""
        with self._icon_lock:
            value, _, stamp = self._current_stop_unlocked(time.time())
            if (getattr(self, '_stop_sampler_closed', False)
                    or getattr(self, '_stop_sampler_target', None) is None
                    or not getattr(self.last_ms, 'ui_stack_ready', False)):
                value, stamp = None, 0.
            return {'stp': int(value) if value is not None else None,
                    'timestamp': stamp,
                    'generation': getattr(self, '_stop_sampler_generation', 0)}

    def stop_diagnostic(self) -> dict:
        with self._icon_lock:
            value, source, _ = self._current_stop_unlocked(time.time())
            return {'value': value, 'source': source, 'memory_sampled_at': self._stop_mem_last_ts,
                    'sampler_running': self._stop_sampler_busy, 'generation': self._stop_sampler_generation}


    def _clear_stack_reuse(self) -> None:
        self._stack_reuse_started = None
        self._stack_reuse_n = 0

    def _reuse_stack_snap(self, *, now: float | None = None) -> Any | None:
        """栈读失败时沿用上一拍 names/ready/line；超时则未就绪。无上一拍则 None。"""
        last_ms = self.last_ms
        if last_ms is None:
            return None
        names = [str(n) for n in list(getattr(last_ms, "ui_stack_names", ()) or ())]
        ready = bool(getattr(last_ms, "ui_stack_ready", False))
        if not ready and not names:
            return None
        from mm_assist.memory.readers.ui_stack import UiStackSnap

        t = float(now if now is not None else time.time())
        if getattr(self, "_stack_reuse_started", None) is None:
            self._stack_reuse_started = t
            self._stack_reuse_n = 0
        self._stack_reuse_n = int(getattr(self, "_stack_reuse_n", 0) or 0) + 1
        elapsed = t - float(self._stack_reuse_started)
        if elapsed > STACK_REUSE_MAX_S or self._stack_reuse_n > STACK_REUSE_MAX_TICKS:
            return UiStackSnap(
                names=[],
                line="—",
                n=0,
                error="stack_reuse_expired",
                ready=False,
            )
        line = "—"
        if self.last is not None:
            line = str(getattr(self.last, "ui_stack", "") or "—")
        return UiStackSnap(
            names=names,
            line=line,
            n=len(names),
            error="stack_read_reused",
            ready=ready,
        )

    def _stack_snap(self) -> Any:
        from dataclasses import replace
        from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader, UiStackSnap, native_ui_reader

        try:
            if self._stack_reader is None:
                self._stack_reader = shared_ui_stack_reader()
            snap = self._stack_reader.read()
            win = self._last_win
            if (win is not None and snap.ready and not snap.error
                    and native_sample_age_valid(time.time()-snap.sampled_ts)):
                read_native,route=native_ui_reader(self._stack_reader,snap,(win.width,win.height),watch=True)
                if not route:
                    self._clear_stack_reuse()
                    return snap
                binding=(getattr(win,'hwnd',None),win.width,win.height)
                native = read_native()
                after = self._stack_reader.read(force=True)
                if (native is not None and after.ready and not after.error
                        and native_sample_age_valid(time.time()-after.sampled_ts)
                        and after.names == snap.names and after.process_identity
                        and after.process_identity == snap.process_identity == native.get('process_identity')
                        and read_native() == native and self._last_win is win
                        and binding==(getattr(win,'hwnd',None),win.width,win.height)):
                    snap = replace(after,mmml_view=native)
                else:
                    snap = replace(after,mmml_view=None)
            self._clear_stack_reuse()
            return snap
        except Exception as exc:
            log.debug("ui stack: %s", exc)
            reused = self._reuse_stack_snap()
            if reused is not None:
                return reused
            return UiStackSnap(line="—", error="stack_read_failed", ready=False)

    def _bind_stack(self, ms: MemSceneInfo | None) -> Any:
        """读栈并写 bits；失败不抛、可复用上一拍。调用方仍须写出 mem_xy/geo。"""
        from mm_assist.memory.readers.ui_stack import UiStackSnap

        stack: Any = None
        try:
            stack = self._stack_snap()
            if ms is not None:
                apply_stack_bits(ms, stack)
            return stack
        except Exception as exc:
            log.debug("ui stack bind: %s", exc)
            stack = self._reuse_stack_snap() or UiStackSnap(
                line="—", error="stack_read_failed", ready=False
            )
            if ms is not None:
                try:
                    apply_stack_bits(ms, stack)
                except Exception as apply_exc:
                    log.debug("ui stack apply: %s", apply_exc)
            return stack


    def tick(self, win: WindowInfo | None = None) -> SceneSnapshot:
        return self.tick_lean(self.ensure_frame(win).to_window())

    def _read_game_phase(self, win):
        return self._phase_reader.read(hwnd=win.hwnd if win is not None else 0)

    def _reset_world(self):
        self._memory_generation += 1
        self._close_stop_sampler()
        self._mem.reload()
        old = self._scene_mem
        callback = old._on_warm_progress
        old.close()
        self._scene_mem = Il2CppSceneReader(old.path)
        self._scene_mem.set_warm_progress(callback)
        if self._stack_reader is not None:
            self._stack_reader.close()
            self._stack_reader = None
        with self._icon_lock:
            reader = self._icon_reader
            self._icon_reader = None
            if self._icon_busy:
                reader = None
            self._icon_summary = None
            self._icon_last_ts = 0.
            self._action_summary = None
            self._action_last_ts = 0.
        if reader is not None:
            reader.close()
        self.last_ms = None
        self.last = None
        self._params_menu_open = None
        self._params_miss_since = 0.
        self._clear_stack_reuse()

    def tick_lean(self, win: WindowInfo | None = None) -> SceneSnapshot:
        """高效：只读内存（坐标 + 界面 + 地理），不截屏、不 OCR。"""
        t0 = time.perf_counter()
        self._last_win = win
        phase = self._read_game_phase(win)
        if self._phase_token is not None and phase.token != self._phase_token:
            self._reset_world()
        self._phase_token = phase.token
        if phase.phase != 'in_game':
            self._maybe_kick_stop_sampler(None)
            self.last_ms = None
            snap = SceneSnapshot(game_phase=phase.phase, game_process=phase.identity,
                ui_detail=PHASE_LABELS.get(phase.phase, phase.phase), ui_source='mem',
                mem_status=PHASE_LABELS.get(phase.phase, phase.phase),
                ts=time.time(), total_ms=(time.perf_counter()-t0)*1000,
                memory_diagnostic={'phase_error': phase.error, 'build': phase.identity})
            self.last = snap
            return snap
        self._stop_sampler_closed = False
        self._maybe_kick_stop_sampler(win)
        hwnd = win.hwnd if win is not None else None
        t_mem = time.perf_counter()
        mp = self._mem.read(hwnd=hwnd, allow_scan=False)
        ms: MemSceneInfo | None = self._scene_mem.read(
            hwnd=hwnd, allow_scan=False, refresh_ui=False, lean_ui_refresh=True
        )
        if ms is None:

            ms = getattr(self._scene_mem, "_cache", None)
        if ms is None:

            ms = MemSceneInfo()
        stack = self._bind_stack(ms)
        mem_ms = (time.perf_counter() - t_mem) * 1000.0
        mem_xy = mp.as_xy() if mp else None
        mem_source = mp.source if mp else ""
        if mp:
            mem_status = "ok"
        else:
            err = self._mem.last_error or "pending"
            if self._mem.resolving or err in ("resolving", "cache_miss"):
                mem_status = "resolving"
            else:
                mem_status = err

        weak_params = ms is None or not str(getattr(ms, "display_name", "") or "").strip()
        if weak_params:
            now_m = time.time()
            if self._params_miss_since <= 0:
                self._params_miss_since = now_m
            elif (
                now_m - self._params_miss_since >= 12.0
                and not self._scene_mem._pause_resolve
                and not self._scene_mem.resolving
            ):
                self._params_miss_since = now_m
                self._kick_scene_warm(hwnd)
        else:
            self._params_miss_since = 0.0

        cur_menu = None if ms is None else ms.menu_open
        if cur_menu is not None and cur_menu != self._params_menu_open:
            self._params_menu_open = cur_menu
            with self._icon_lock:
                self._icon_last_ts = 0.0
            try:
                self._scene_mem._next_ui_refresh = 0.0
            except Exception:
                pass
        elif cur_menu is not None:
            self._params_menu_open = cur_menu
        ui, detail, lv, geo, mem_ui, mem_geo, ui_src = classify_ui_mode(
            ms, regions=self._regions
        )
        cw, ch = 1920, 1440
        if win is not None:
            cw, ch = int(win.width), int(win.height)
            self._last_win = win

        self._refresh_icons(client_w=cw, client_h=ch)
        with self._icon_lock:
            rel_icons = self._icon_summary
        snap = SceneSnapshot(
            game_phase=phase.phase,
            game_process=phase.identity,
            ui=ui,
            ui_detail=detail,
            ui_source=ui_src,
            ui_params=self._params_line(ms),
            ui_stack=str(getattr(stack, "line", "") or "—"),
            ui_relation=format_ui_relation(
                ms, ui, detail, icons=rel_icons
            ),
            ui_fine=self._fine_line(ms),
            map_level=lv,
            geo=geo,
            in_dunbarton_town=None,
            mem_xy=mem_xy,
            mem_addr="",
            mem_status=mem_status,
            mem_source=mem_source,
            mem_ui=mem_ui,
            mem_geo=mem_geo,
            pixel_hints=[],
            ocr_ms=0.0,
            mem_ms=mem_ms,
            total_ms=(time.perf_counter() - t0) * 1000.0,
            ts=time.time(),
            blob_sample="",
        )
        snap.memory_diagnostic = self.memory_diagnostic(stack_error=str(getattr(stack, 'error', '') or ''))
        snap.stop_diagnostic = self.stop_diagnostic()
        self.last = snap
        self.last_ms = ms
        return snap

    def memory_diagnostic(self, *, stack_error: str = '') -> dict:
        from mm_assist.memory.diagnostics import memory_diagnostic
        from mm_assist.memory.process import pid_from_hwnd
        win = getattr(self, '_last_win', None)
        pid = pid_from_hwnd(int(getattr(win, 'hwnd', 0) or 0)) if win else None
        stack = getattr(self, '_stack_reader', None)
        return memory_diagnostic(pid, stack_error=stack_error or str(getattr(stack, 'last_error', '') or ''))
