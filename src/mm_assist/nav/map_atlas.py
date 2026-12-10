"""歐拉大陸地图：开图 → 原生地图定位 → 指定 NPC 前往。

调用：一键修理；边界与验收见 docs/PRODUCT.md、docs/TESTING.md。
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np

from mm_assist.perception.map_classify import _blob
from mm_assist.safety.input import click_client, drag_client
from mm_assist.platform.capture import save_capture
from mm_assist.config import AppConfig, ROOT
from mm_assist.perception.list_ocr import normalize_text
from mm_assist.perception.ocr import OcrLine
from mm_assist.nav.compat import AbortRequested, GuardError, check_abort, in_production_mode, in_test_mode, prefer_visible_clicks, production_click_method, timed_action
from mm_assist.platform.window import WindowInfo, focus_window, is_foreground, refresh_window

if TYPE_CHECKING:
    from mm_assist.life_execute.ui_logic import UiWhere

log = logging.getLogger(__name__)

MapState = Literal[
    "hud",
    "map",
    "continent",
    "region",
    "npc_card",
    "traveling",
    "dialog",
    "unknown",
    "map_button_missing",
]


CLOSE_XY = (1905, 28)



MAP_NAVIGATION_CONFIG_REL = Path('knowledge/ui/config/map_navigation.json')


@dataclass
class MapHit:
    kind: str
    text: str
    nx: float
    ny: float
    score: float = 0.0


@dataclass
class MapSnapshot:
    state: MapState
    blob: str
    lines: list[OcrLine] = field(default_factory=list)
    regions: list[MapHit] = field(default_factory=list)
    path: Path | None = None








def _click(
    win: WindowInfo,
    cx: int,
    cy: int,
    *,
    hold_s: float = 0.08,
    method: str = "sendinput",
) -> bool:
    """默认走生产点击方式；测试模式默认 sendinput，显式 unity_hook 可失焦。

    状态栏一键修开了 prefer_visible_clicks 时：强制 sendinput（系统鼠标会动），
    仅在失焦时补一次 focus（不算反复抢前台）。
    """
    from mm_assist.nav.compat import check_abort
    from mm_assist.nav.compat import in_test_mode, prefer_visible_clicks
    from mm_assist.nav.compat import production_click_method
    from mm_assist.platform.window import is_foreground

    check_abort()
    t0 = time.monotonic()
    m = (method or "sendinput").lower()
    refocus = False
    from mm_assist.safety.input import foreground_input_enabled
    if foreground_input_enabled(win.hwnd):
        m = 'sendinput'
    elif in_test_mode():
        if m not in ("unity_hook", "hook"):
            m = "sendinput"
        refocus = _steal_focus_allowed() and m in ("sendinput", "si")
    elif prefer_visible_clicks() and m not in ("unity_hook", "hook", "postmessage", "post"):
        m = "sendinput"
        if not is_foreground(win.hwnd):
            focus_window(win.hwnd)
            time.sleep(0.05)
        refocus = False
    elif m in ("sendinput", "si"):
        m, _ = production_click_method()
        if m in ("sendinput", "si") and _steal_focus_allowed():
            focus_window(win.hwnd)
        refocus = _steal_focus_allowed() and m in ("sendinput", "si")
    log.info("map_click (%d,%d) method=%s refocus=%s", int(cx), int(cy), m, refocus)
    accepted=click_client(
        win,
        cx,
        cy,
        method=m,
        refocus=refocus,
        hold_s=hold_s,
    )
    if prefer_visible_clicks():
        from mm_assist.tool_repair import pace_op_step

        pace_op_step(t0)
    return accepted




def _wait_foreground_before_click() -> None:
    """切到游戏前台后先等 1s 再点（Unity 未就绪会吞点击）。"""
    try:
        from mm_assist.nav.compat import in_test_mode

        if in_test_mode():
            return
    except Exception:
        pass
    time.sleep(1.0)


def _focus_for_map_open(win: WindowInfo) -> bool:
    """开图前对焦：sendinput 须前台；禁失焦 unity_hook 点空后记 map_open_fail。

    返回是否已在前台——未对上时调用方必须放弃点击（否则点到人的窗口上）。

    状态栏「一键修理」会 ``prefer_visible_clicks``：点按钮瞬间 human_busy，须
    ``force`` 抢焦，否则 focus_fail 假「开图失败」。
    """
    from mm_assist.platform.window import bring_to_foreground, focus_window, is_foreground

    force = False
    try:
        from mm_assist.nav.compat import in_production_mode, prefer_visible_clicks

        force = bool(prefer_visible_clicks() or in_production_mode())
    except Exception:
        force = False
    try:
        if is_foreground(win.hwnd):
            _wait_foreground_before_click()
            return True
        bring_to_foreground(win.hwnd, retries=3, settle_s=0.08, force=force)
        if not is_foreground(win.hwnd):
            focus_window(win.hwnd, force=force)
            time.sleep(0.05)
        ok = bool(is_foreground(win.hwnd))
        if ok:
            _wait_foreground_before_click()
        return ok
    except Exception:
        return False


def _click_map_open(
    win: WindowInfo,
    cx: int,
    cy: int,
    *,
    hold_s: float = 0.10,
) -> str:
    """开图专用点击：强制 sendinput + 对焦；禁被 production 改写为 unity_hook。

    返回 ``ok`` / ``focus_fail`` / ``yield_focus``。``focused=False`` 一律不点。
    """
    from mm_assist.safety.input import release_mouse_buttons
    from mm_assist.nav.compat import check_abort

    check_abort()
    focused = _focus_for_map_open(win)
    release_mouse_buttons()
    sx, sy = int(cx), int(cy)
    if not focused:
        blocked = ""
        try:
            from mm_assist.platform.window import focus_steal_block_reason

            blocked = str(focus_steal_block_reason() or "")
        except Exception:
            blocked = ""
        extra = f" yield_focus={blocked}" if blocked else ""
        log.warning(
            "map_open_click focus_fail (%d,%d)：未对焦不点%s",
            sx,
            sy,
            extra,
        )
        return "focus_fail"
    log.info("map_open_click (%d,%d) method=sendinput focus=1", sx, sy)
    clicked = click_client(win, sx, sy, method="sendinput", refocus=False, hold_s=hold_s)
    if not clicked:
        log.warning("map_open_click yield_focus (%d,%d)：让行未点", sx, sy)
        return "yield_focus"
    return "ok"


def _click_norm(
    win: WindowInfo,
    nx: float,
    ny: float,
    *,
    method: str = "sendinput",
) -> bool:
    from mm_assist.nav.compat import check_abort

    check_abort()
    return _click(win, int(nx * win.width), int(ny * win.height), method=method)


def _steal_focus_allowed() -> bool:
    """一键修/长挂 production：禁止抢前台（Q1=A）。Agent 测试模式仍可。"""
    from mm_assist.nav.compat import in_production_mode, in_test_mode

    if in_production_mode():
        return False
    if in_test_mode():
        return True

    return False


def _map_ui_settle(kind: str = "step") -> float:
    from mm_assist.nav.compat import in_production_mode, prefer_visible_clicks


    fast = {
        "open": 2.8,
        "drag": 1.4,
        "click": 2.0,
        "breadcrumb": 2.0,
        "after_goto": 0.55,
        "step": 1.6,
    }
    slow = {
        "open": 3.5,
        "drag": 2.0,
        "click": 2.5,
        "breadcrumb": 2.5,
        "after_goto": 1.0,
        "step": 2.0,
    }
    table = fast if (prefer_visible_clicks() or in_production_mode()) else slow
    return float(table.get(kind, table["step"]))


def _grab_map_frame(
    cfg: AppConfig, win: WindowInfo, *, settle_s: float = 0.05
) -> tuple[WindowInfo, np.ndarray]:
    return _foreground_grab(cfg, win, settle_s=settle_s)


def _grab_navigation_client(cfg: AppConfig, win: WindowInfo) -> np.ndarray:
    """Map auto capture uses a fresh rendered frame, with no shared-backend change.

    BitBlt can keep returning a nonblack old HUD while MapUIState is open.
    PrintWindow was independently checked against the visible client frame.
    Explicit capture settings remain authoritative; failure stops navigation.
    """
    from mm_assist.platform.capture import Grabber

    method = str(cfg.window.capture_method or 'auto').lower()
    grabber = Grabber('printwindow' if method == 'auto' else method)
    try:
        return grabber.grab_client(win)
    finally:
        grabber.close()


def _foreground_grab(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    settle_s: float = 0.25,
) -> tuple[WindowInfo, np.ndarray]:
    """地图链路截「游戏框」。production 不置前（PrintWindow/mss 可读）。"""
    steal = _steal_focus_allowed()
    if steal:
        focus_window(win.hwnd)
        time.sleep(max(0.0, settle_s))
    elif settle_s > 0:
        time.sleep(min(0.05, settle_s))
    win = refresh_window(win)
    from mm_assist.perception.game_frame import get_frame

    fr = get_frame()
    if fr is not None:
        fr.refresh()
        win = fr.to_window()
    img = _grab_navigation_client(cfg, win)
    from mm_assist.safety.input import foreground_input_enabled
    if steal and not foreground_input_enabled(win.hwnd) and not is_foreground(win.hwnd):
        focus_window(win.hwnd)
        time.sleep(max(0.05, settle_s * 0.5))
        win = refresh_window(win)
        img = _grab_navigation_client(cfg, win)
    return win, img


def snap(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    min_conf: float = 0.30,
    save_prefix: str | None = None,
    grab_settle_s: float = 0.25,
) -> tuple[WindowInfo, np.ndarray, list[OcrLine], Path | None]:
    from mm_assist.nav.compat import check_abort

    check_abort()
    win, img = _foreground_grab(cfg, win, settle_s=grab_settle_s)
    path = None
    if save_prefix:
        path = save_capture(img, cfg.resolve(cfg.paths.captures), prefix=save_prefix)
    return win, img, [], path




def _current_map_observation(frame: np.ndarray | None, win: WindowInfo) -> UiWhere | None:
    """Read fresh page parameters, without promoting the map to any tier."""
    from mm_assist.life_execute.ui_logic import resolve_navigation

    if frame is None or getattr(frame, 'size', 0) == 0:
        return None
    if frame.shape[:2] != (win.height, win.width):
        return None
    try:
        where = resolve_navigation(frame,native_only=True)
        age = time.time() - float(where.stack_sampled_ts)
        if (not where.stack_ready or where.node not in {'map', 'map_continent', 'map_dunbarton'}
                or not math.isfinite(age) or not -.5 <= age <= 3):
            return None
        return where
    except Exception as exc:
        log.debug('current map parameters unavailable: %s', exc)
        return None


def _current_map_parameters(frame: np.ndarray | None, win: WindowInfo) -> str | None:
    where = _current_map_observation(frame, win)
    return where.node if where is not None else None


def _click_ulara_breadcrumb(lines: list[OcrLine], win: WindowInfo, *, frame=None) -> bool:
    """Fresh map parameters authorize one configured client-frame click."""
    node = _current_map_parameters(frame, win)
    if node is None:
        return False
    try:
        spec = json.loads((ROOT / MAP_NAVIGATION_CONFIG_REL).read_text(encoding='utf-8'))['ulara_breadcrumb']
        dw, dh = spec['design_resolution']
        x, y = spec['client_xy']
        if (any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
                for v in (dw, dh, x, y)) or not 0 <= x < dw or not 0 <= y < dh):
            raise ValueError('invalid fixed map coordinate')
        cx, cy = int(x * win.width / dw), int(y * win.height / dh)
    except Exception as exc:
        log.warning('歐拉 fixed click unavailable: %s', exc)
        return False
    log.info('click 歐拉 fixed client point (%d,%d), current page=%s', cx, cy, node)
    return _click(win,cx,cy,hold_s=.30,method='sendinput') is not False


def _map_selection_key(where):
    return (where.map_resource, where.map_view['map_type']) if where and where.map_view else None


def _native_map_level(where):
    return {'map_continent': 'continent', 'map_dunbarton': 'town'}.get(getattr(where, 'node', None), 'unknown')


def click_ulara_and_read_map(cfg, win, lines):
    from mm_assist.nav.compat import check_abort

    win, before = _grab_map_frame(cfg, win, settle_s=.04)
    initial = _current_map_observation(before, win)
    click_ulara_and_read_map.last_changed = False
    if initial is None or not _click_ulara_breadcrumb(lines, win, frame=before):
        return win, [], _native_map_level(initial)
    deadline = time.monotonic() + _map_ui_settle('breadcrumb')
    while True:
        check_abort()
        win, img = _grab_map_frame(cfg, win, settle_s=.05)
        current = _current_map_observation(img, win)
        changed = current is not None and _map_selection_key(current) != _map_selection_key(initial)
        if changed or time.monotonic() >= deadline:
            break
        time.sleep(min(.05, max(0., deadline-time.monotonic())))
    click_ulara_and_read_map.last_changed = changed
    return win, [], _native_map_level(current)


click_ulara_and_read_map.last_changed = False


def _find_map_open_btn_xy(img: np.ndarray, win: WindowInfo, *, native_where=None) -> tuple[int, int] | None:
    from mm_assist.perception.hud_entry_locator import locate_hud_entry
    if img is not None and img.shape[:2]!=(win.height,win.width):return None
    if list((getattr(native_where,'mmml_view',None) or {}).get('screen_size',()))!=[win.width,win.height]:return None
    hit=locate_hud_entry({'id':'map'},img,native_where=native_where)
    return tuple(hit['click']['client']) if hit['accepted'] else None


def _note_open_map_polls(n: int) -> None:
    """累加父层 timed_action 的 polls。无栈则忽略。不碰 walk_ms/overhead_ms。"""
    if n <= 0:
        return
    try:
        from mm_assist.nav.compat import _timing_stack

        stack = _timing_stack.get()
        if not stack:
            return
        ctx = stack[-1]
        prev = ctx.get("polls")
        try:
            base = int(prev) if prev is not None else 0
        except (TypeError, ValueError):
            base = 0
        ctx["polls"] = base + int(n)
    except Exception:
        return


def open_map(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    settle: float = 1.0,
    skip_precheck: bool = False,
) -> MapSnapshot:
    from mm_assist.safety.input import release_mouse_buttons
    from mm_assist.nav.compat import check_abort, in_production_mode, prefer_visible_clicks
    from mm_assist.life_execute.ui_logic import resolve_navigation

    if prefer_visible_clicks():
        settle = max(float(settle), .35)
    elif in_production_mode() and settle > .45:
        settle = .35
    timeout = max(float(settle), _map_ui_settle('open'))
    if not skip_precheck:
        win = dismiss_pre_map_blockers(cfg, win)
    win, img = _grab_map_frame(cfg, win, settle_s=.05)
    if _current_map_parameters(img, win) is not None:
        return MapSnapshot(state='map', blob='', lines=[])

    _focus_for_map_open(win)
    release_mouse_buttons()
    where = resolve_navigation(img, native_only=True, hud_entry='map')
    xy = _find_map_open_btn_xy(img, win, native_where=where)
    if xy is None:
        return MapSnapshot(state='map_button_missing', blob='', lines=[])
    tag = _click_map_open(win, *xy, hold_s=.10)
    _note_open_map_polls(1)
    log.info('open_map native %s tag=%s', xy, tag)
    if tag == 'ok':
        deadline = time.monotonic()+timeout
        while True:
            check_abort()
            win, img = _grab_map_frame(cfg, win, settle_s=0)
            if _current_map_parameters(img, win) is not None:
                return MapSnapshot(state='map', blob='', lines=[])
            remaining = deadline-time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(.12, remaining))
    return MapSnapshot(state='unknown', blob='', lines=[])


def _drag_map(
    win: WindowInfo,
    *,
    dx: int,
    dy: int,
    cx: int | None = None,
    cy: int | None = None,
    duration_s: float = 0.45,
    force_method: str | None = None,
) -> None:
    """在地图画布上拖拽：内容随手指移动（dx>0 画面右移=看左边）。

    force_method：大陆段建议 ``postmessage``（REQ_C3_ONE_CLICK 不崩鼠标）；
    测试模式默认仍 sendinput（town 实机曾需）。结束必抬键。
    """
    from mm_assist.safety.input import release_mouse_buttons
    from mm_assist.nav.compat import in_test_mode
    from mm_assist.nav.compat import check_abort
    from mm_assist.nav.compat import production_click_method

    check_abort()
    if force_method:
        method = force_method
        do_focus = method in ("sendinput", "si")
    elif in_test_mode():


        method, do_focus = "sendinput", True
    else:
        method, do_focus = production_click_method()

    from mm_assist.safety.input import foreground_input_enabled
    if (do_focus or method in ("sendinput", "si")) and not foreground_input_enabled(win.hwnd):
        if not in_test_mode():
            focus_window(win.hwnd)
            time.sleep(0.08)
        elif not is_foreground(win.hwnd):
            focus_window(win.hwnd)
            time.sleep(0.08)
    x0 = cx if cx is not None else win.width // 2
    y0 = cy if cy is not None else int(win.height * 0.55)

    x0 = min(max(x0, int(win.width * 0.25)), int(win.width * 0.75))
    y0 = min(max(y0, int(win.height * 0.25)), int(win.height * 0.75))
    x1 = min(max(x0 + dx, 80), win.width - 80)
    y1 = min(max(y0 + dy, 120), win.height - 120)
    try:
        drag_client(
            win,
            x0,
            y0,
            x1,
            y1,
            method=method,
            refocus=False,
            steps=18,
            duration_s=duration_s,
        )
    finally:
        release_mouse_buttons()


def _map_target_view(win,*,npc=None,place=None,pan=False):
    from mm_assist.memory.process import pid_from_hwnd
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader,MAP_LISTENER_COMPANIONS,selected_map_view
    if npc is not None and place is not None:return None
    marker=npc is not None or place is not None
    reader=shared_ui_stack_reader();read=getattr(reader,'read_map_place_ui' if place is not None else 'read_map_marker_ui' if marker else 'read_map_npc_ui',None)
    if read is None:return None
    before=reader.read(force=True)
    required={'MapUIInstance'} if marker else {'MapLocationPanelUIInstance','MapLocationPanelUIState','MapUIInstance'}
    if (not before.ready or before.error or not set(before.names)<=MAP_LISTENER_COMPANIONS
            or any(before.names.count(name)!=1 for name in required)
            or marker and any(name in before.names for name in ('MapLocationPanelUIInstance','MapLocationPanelUIState'))
            or not selected_map_view(before.map_view)):return None
    options={'place':place} if place is not None else {'npc':npc} if marker else {}
    if pan:options['pan']=True
    first=read(win.width,win.height,**options)
    if pan and isinstance(first,dict) and first.get('pan',{}).get('following_player'):
        check_abort();time.sleep(.08);check_abort()
    second=read(win.width,win.height,**options);after=reader.read(force=True)
    if (not isinstance(first,dict) or first!=second
            or first.get('profile')!=('map_marker' if marker else 'map_npc')
            or first.get('src')!=('unity_prefab' if marker else 'mmml')
            or marker and first.get('place_name' if place is not None else 'npc_name')!=(place if place is not None else npc)
            or not marker and first.get('present') is not True or first.get('error') or first.get('diagnostic_only')
            or not after.ready or after.error or before.names!=after.names
            or before.map_identity!=after.map_identity or list(before.map_identity or ())!=first.get('map_identity')
            or before.map_view!=after.map_view or not before.process_identity
            or before.process_identity!=after.process_identity or first.get('process_identity')!=before.process_identity
            or pid_from_hwnd(win.hwnd)!=first.get('game_pid')
            or any(not -.05<=time.time()-snap.sampled_ts<=1.5 for snap in (before,after))):return None
    identity=first.get('identity')
    if (not isinstance(identity,(list,tuple)) or len(identity)!=(14 if marker else 13)
            or any(type(value) is not int or value<0x10000 for value in identity)
            or list(identity[1:4])!=first['map_identity']):return None
    if pan:
        identity=first.get('pan',{}).get('identity',[])
        if (len(identity)!=8 or any(type(v) is not int or v<0x10000 for v in identity)
                or first.get('screen_size')!=[win.width,win.height]):return None
    return {**first,'selected_map_view':selected_map_view(before.map_view)} if place is not None else first


def _npc_card_view(win):
    return _map_target_view(win)


def resolve_goto_click(
    lines: list[OcrLine],
    img: np.ndarray,
    win: WindowInfo,
    *,
    allow_fallback: bool = False,
    npc: str | None = None,
) -> MapHit | None:
    from mm_assist.perception.process_sense import _memory_facility_button
    from mm_assist.perception.item_sense import fold_zh
    native=_npc_card_view(win)
    if npc and (not native or fold_zh(native['npc_name'])!=fold_zh(npc)):return None
    hit=_memory_facility_button(None,native,'前往此處','',client_size=(win.width,win.height)) if native else None
    if not hit or not hit.get('ok'):return None
    x,y=hit['click_client']
    return MapHit(kind='native',text='前往此處',nx=x/win.width,ny=y/win.height,score=1.)


def ensure_map_closed(cfg: AppConfig, win: WindowInfo, *, rounds: int = 1) -> WindowInfo:
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.life_execute.ui_nav import locate_edge

    check_abort()
    win = refresh_window(win)
    where = resolve_navigation(native_only=True, client_size=(win.width, win.height))
    for _ in range(max(1, rounds)):
        if where.node not in {'map', 'map_continent', 'map_dunbarton'}:
            return win
        xy = locate_edge({'id': 'map_dunbarton_x_main_hud'}, None, native_only=True,
            memory_view=where.mmml_view, client_size=(win.width, win.height))
        if not xy:
            return win
        check_abort()
        if _click(win, *xy) is False:
            return win
        time.sleep(.35)
        win = refresh_window(win)
        where = resolve_navigation(native_only=True, client_size=(win.width, win.height))
    return win


def _arrival_observation(stack_reader, action_reader, win):
    from mm_assist.memory.process import pid_from_hwnd
    from mm_assist.memory.readers.ui_stack import DIALOGUE_NAMES, MAP_LISTENER_COMPANIONS
    from mm_assist.life_execute.repair_dialog import _DIALOGUE_CHROME

    before = stack_reader.read(force=True)
    stop = action_reader.read_stop_state(client_w=win.width, client_h=win.height)
    after = stack_reader.read(force=True)
    identity = before.process_identity
    if (not before.ready or not after.ready or before.error or after.error
            or not identity or identity.get('verified') is not True
            or identity.get('pid') != pid_from_hwnd(win.hwnd)
            or identity != after.process_identity or before.names != after.names
            or any(not -.05 <= time.time()-s.sampled_ts <= 1.5 for s in (before, after))):
        return '', None
    stp = (stop['stop_visible'] if stop and stop.get('game_pid') == identity['pid']
           and stop.get('process_identity') == identity and type(stop.get('stop_visible')) is bool else None)
    names = set(before.names)
    hud = {'HudUIStepState', 'TutorialTooltipUIState'}
    if (names & (DIALOGUE_NAMES | {'SkipButtonUIState'})
            and names <= DIALOGUE_NAMES | _DIALOGUE_CHROME | hud | {'SkipButtonUIState'}):
        return 'dialog', stp
    if ('MapUIInstance' in names and names <= MAP_LISTENER_COMPANIONS
            and before.map_identity and before.map_identity == after.map_identity
            and before.map_view and before.map_view == after.map_view):
        return 'map', stp
    if stp is not None and names <= hud and (names or before.empty_confirmed and after.empty_confirmed):
        return 'hud', stp
    return '', stp


def wait_stop_then_dialog(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    timeout_s: float = 60.0,
    poll: float = 0.50,
    idle_abort_s: float = 5.0,
    no_motion_abort_s: float = 5.0,
    settle_s: float = 0.0,
) -> tuple[bool, MapState, str]:
    from mm_assist.memory.readers.hud_action import Il2CppHudActionReader
    from mm_assist.memory.readers.ui_stack import Il2CppUiStackReader
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.life_execute.ui_nav import locate_edge
    from mm_assist.tool_repair import op_cancelled

    if settle_s > 0:
        time.sleep(float(settle_s))
    action_reader = Il2CppHudActionReader()
    stack_reader = Il2CppUiStackReader()
    try:
        t0 = time.time()
        idle_since = None
        saw_stp1 = False
        last: MapState = 'unknown'
        detail = ''
        closed_map_once = False
        while timeout_s <= 0 or time.time()-t0 < timeout_s:
            if op_cancelled():
                return False, last, 'cancelled'
            win = refresh_window(win)
            try:
                node, stp = _arrival_observation(stack_reader, action_reader, win)
            except OSError:
                node, stp = '', None
            last = 'traveling' if stp is True else node or 'unknown'
            if node == 'dialog':
                return True, 'dialog', f'dlg native stp={stp}'
            if stp is True:
                saw_stp1 = True
                idle_since = None
                detail = 'stp1'
            elif node == 'map' and not closed_map_once:
                where = resolve_navigation(reader=stack_reader, native_only=True,
                    client_size=(win.width, win.height))
                if where.node in {'map', 'map_continent', 'map_dunbarton'}:
                    xy = locate_edge({'id': 'map_dunbarton_x_main_hud'}, None,
                        native_only=True, memory_view=where.mmml_view,
                        client_size=(win.width, win.height))
                    if xy and _click(win, *xy) is not False:
                        closed_map_once = True
                        detail = 'closed_map_after_walk'
                        time.sleep(.3)
                        continue
            if idle_abort_s > 0 and not saw_stp1:
                if stp is False and node == 'hud':
                    if idle_since is None:
                        idle_since = time.time()
                    if time.time()-idle_since >= idle_abort_s:
                        return False, last, f'idle_abort never_stp1 after {idle_abort_s:.0f}s'
                else:
                    idle_since = None
            time.sleep(poll)
        return False, last, f'timeout detail={detail} saw_stp1={saw_stp1}'
    finally:
        action_reader.close()
        stack_reader.close()




def _region_id_for_name(region: str) -> str:
    """地区显示名 → atlas 目录 id（v1 仅杜巴頓）。"""
    t = normalize_text(region)
    if "杜巴" in t:
        return "dunbarton"

    return re.sub(r"[^\w]+", "_", region).strip("_").lower() or "unknown"


def registered_nerys_avatar(img: np.ndarray, win: WindowInfo,*,npc='奈麗絲') -> MapHit | None:
    from mm_assist.perception.process_sense import _memory_facility_button
    native=_map_target_view(win,npc=npc)
    hit=_memory_facility_button(None,native,npc,'',client_size=(win.width,win.height)) if native else None
    if not hit or not hit.get('ok'):return None
    x,y=hit['click_client']
    if not (.08<=x/win.width<=.92 and .12<=y/win.height<=.88):return None
    return MapHit(kind='native',text=npc,nx=x/win.width,ny=y/win.height,score=1.)


def _click_native_town_avatar(win,*,npc,region,region_id):
    from mm_assist.perception.item_sense import fold_zh
    check_abort()
    win=refresh_window(win)
    avatar=registered_nerys_avatar(None,win,npc=npc)
    if avatar is None:
        return {'ok':False,'stage':'npc_avatar_unverified','error':'当前NPC头像未就绪','verified':False}
    _click_norm(win,avatar.nx,avatar.ny)
    deadline=time.monotonic()+_map_ui_settle('click')
    native=None
    while time.monotonic()<deadline:
        check_abort();native=_npc_card_view(win)
        if native:break
        time.sleep(.08)
    name=native['npc_name'] if native else ''
    ok=fold_zh(name)==fold_zh(npc)
    with timed_action('step_verify_npc_card',note=npc) as ctx:
        ctx.update(ok=ok,note=name[:60])
    return {'ok':ok,'stage':'npc_card','detail':'npc_card_ok' if ok else 'npc_card_unverified',
        'region':region,'npc':npc,'region_id':region_id,'clicked_nx':avatar.nx,'clicked_ny':avatar.ny,
        'blob':name[:120],'verified':ok,'in_town':True,'seek':'memory'}


def _map_pan_step(view,win):
    from mm_assist.safety.input import _segment_intersects_rect
    context=view['pan']
    if context['enabled'] is not True:return None
    x,y,w,h=view['rectangles'][0];tx,ty=x+w/2,y+h/2
    if .08*win.width<=tx<=.92*win.width and .12*win.height<=ty<=.88*win.height:return None
    dx=round(max(-win.width*.25,min(win.width*.25,win.width/2-tx)))
    dy=round(max(-win.height*.25,min(win.height*.25,win.height/2-ty)))
    if max(abs(dx),abs(dy))<4:return None
    x,y,w,h=context['area']
    left=max(x,win.width*.25,80-dx);top=max(y,win.height*.25,120-dy)
    right=min(x+w,win.width*.75,win.width-80-dx);bottom=min(y+h,win.height*.75,win.height-120-dy)
    regions=[(left,top,right,bottom)] if min(right-left,bottom-top)>8 else []
    blockers=[(x-4,y-4,x+w+4,y+h+4) for x,y,w,h in context['blockers']]
    for a,b,c,d in blockers:
        for sx,sy in [(0,0),(-dx,-dy)]:
            expanded=(a+sx,b+sy,c+sx,d+sy);remainder=[]
            for l,t,r,bottom in regions:
                x0,y0=max(l,expanded[0]),max(t,expanded[1])
                x1,y1=min(r,expanded[2]),min(bottom,expanded[3])
                if x1<=x0 or y1<=y0:remainder.append((l,t,r,bottom));continue
                remainder.extend((a,b,c,d) for a,b,c,d in [(l,t,x0,bottom),(x1,t,r,bottom),
                    (x0,t,x1,y0),(x0,y1,x1,bottom)] if min(c-a,d-b)>8)
            regions=remainder
    regions.sort(key=lambda r:-(r[2]-r[0])*(r[3]-r[1]))
    for l,t,r,b in regions:
        x,y=round((l+r)/2),round((t+b)/2)
        if (l<x<r and t<y<b and not any(_segment_intersects_rect(x,y,x+dx,y+dy,*box) for box in blockers)):
            return x,y,dx,dy
    return None


def _pan_map_marker(win,before,step,*,npc=None,place=None):
    current=_map_target_view(win,**({'place':place} if place is not None else {'npc':npc}),pan=True)
    if place is not None and current and current.get('selected_map_view')!=before.get('selected_map_view'):
        raise GuardError('当前大陆地图资源已变化，停止原生拖图')
    if current!=before:
        return {'ok':False,'stage':'drag','error':'地图拖动前位置已变化','verified':False}
    x,y,dx,dy=step
    _drag_map(win,cx=x,cy=y,dx=dx,dy=dy,duration_s=.35,
        force_method='sendinput' if prefer_visible_clicks() or in_test_mode() else None)
    deadline=time.monotonic()+_map_ui_settle('drag');after=None
    while time.monotonic()<deadline:
        check_abort()
        if vars(refresh_window(win))!=vars(win):
            return {'ok':False,'stage':'drag','error':'游戏客户区已变化','verified':False}
        after=_map_target_view(win,**({'place':place} if place is not None else {'npc':npc}),pan=True)
        if after:
            fields=['map_identity','process_identity','game_pid']+(
                ['place_name','location_type','selected_map_view'] if place is not None else ['npc_sheet_id'])
            if any(after.get(k)!=before.get(k) for k in fields):
                return {'ok':False,'stage':'drag','error':'地图目标已变化','verified':False}
            if after['rectangles']!=before['rectangles']:break
        time.sleep(.08)
    if not after:return {'ok':False,'stage':'drag','error':'地图移动尚未核验','verified':False}
    old,new=before['rectangles'][0],after['rectangles'][0]
    a,b=old[0]+old[2]/2,old[1]+old[3]/2;c,d=new[0]+new[2]/2,new[1]+new[3]/2
    progress=math.hypot(a-win.width/2,b-win.height/2)-math.hypot(c-win.width/2,d-win.height/2)
    if progress<1 or (c-a)*dx+(d-b)*dy<=0:
        return {'ok':False,'stage':'drag','error':'地图位置未接近目标','verified':False}
    return {'ok':True,'progress':progress}


def town_pixel_click_npc(cfg,win,*,region='杜巴頓',npc='奈麗絲',region_id=None):
    try:
        for index in range(9):
            ready_deadline=time.monotonic()+_map_ui_settle('click')
            while True:
                check_abort();win=refresh_window(win)
                if registered_nerys_avatar(None,win,npc=npc) is not None:
                    result=_click_native_town_avatar(win,npc=npc,region=region,
                        region_id=region_id or _region_id_for_name(region))
                    if result.get('stage')!='npc_avatar_unverified':return result
                before=_map_target_view(win,npc=npc,pan=True)
                step=_map_pan_step(before,win) if before else None
                if step is not None:
                    if index==8:
                        return {'ok':False,'stage':'npc_avatar_unverified','error':'当前NPC地图位置未就绪','verified':False}
                    break
                if time.monotonic()>=ready_deadline:
                    return {'ok':False,'stage':'npc_avatar_unverified','error':'当前NPC地图位置未就绪','verified':False}
                time.sleep(.08)
            with timed_action('town_native_pan',note=npc) as ctx:
                moved=_pan_map_marker(win,before,step,npc=npc)
                if not moved['ok']:return moved
                ctx.update(ok=True,note=f"{moved['progress']:.1f}")
    except AbortRequested:
        return {'ok':False,'stage':'aborted','error':'用户停止','verified':False}
    except GuardError as exc:
        return {'ok':False,'stage':'guard','error':str(exc)[:160],'verified':False}
    finally:
        from mm_assist.safety.input import release_mouse_buttons
        release_mouse_buttons()


def map_goto(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    region: str,
    npc: str,
    timeout_s: float = 60.0,
    idle_abort_s: float = 5.0,
    prefer_npc_name: bool = True,
    max_attempts: int = 1,
    wait_arrive: bool = True,
) -> dict:
    """原生地图导航：近距杜巴頓 town 直达；远距拖地图找城→前往（默认不重试）。

    输入授权由调用者的有效租约和输入门控负责。
    """
    from mm_assist.nav.compat import AbortRequested, check_abort

    from mm_assist.perception.game_frame import ensure_game_frame


    ensure_game_frame(cfg, win, persist=True)
    last: dict = {"ok": False, "stage": "start"}
    try:
        for attempt in range(max(1, max_attempts)):
            check_abort()
            abort_s = idle_abort_s
            if attempt > 0:
                win = ensure_map_closed(cfg, win, rounds=1)
                time.sleep(0.25)
            last = _map_goto_once(
                cfg,
                win,
                region=region,
                npc=npc,
                timeout_s=timeout_s,
                idle_abort_s=abort_s,
                wait_arrive=wait_arrive,
            )
            last["attempt"] = attempt
            if last.get("ok"):
                return last
            detail = str(last.get("detail") or "")
            err = str(last.get("error") or "")

            if any(
                k in err
                for k in (
                    "无前往/传送",
                    "放弃空等",
                    "卡片无",
                    "未找到杜巴頓地名",
                    "拖地图仍未找到杜巴頓",
                    "未进城镇详图",
                    "未见杜巴頓标签",
                    "match_score_fail",
                )
            ):
                break
            retryable = (
                "idle_abort" in detail
                or "製作台" in err
                or "顶栏无杜巴" in err
                or "顶栏非杜巴" in err
            )
            if attempt + 1 < max_attempts and retryable:
                log.warning("map_goto retryable=%s attempt=%d", detail or err, attempt)
                continue
            break
        return last
    except AbortRequested:
        return {
            "ok": False,
            "stage": "aborted",
            "error": "用户停止",
            "verified": False,
        }
    except Exception as exc:
        from mm_assist.nav.compat import GuardError

        if isinstance(exc, GuardError):
            from mm_assist.safety.input import release_mouse_buttons

            release_mouse_buttons()
            return {
                "ok": False,
                "stage": "guard",
                "error": str(exc)[:160],
                "verified": False,
            }
        raise
    finally:

        from mm_assist.safety.input import release_mouse_buttons

        release_mouse_buttons()


def dismiss_pre_map_blockers(cfg: AppConfig, win: WindowInfo) -> WindowInfo:
    """开图前处理已识别的弹窗与页面。"""
    from mm_assist.safety.input import release_mouse_buttons
    from mm_assist.nav.compat import check_abort
    from mm_assist.perception.network_retry import observe_network_retry
    from mm_assist.life_execute.repair_dialog import click_skip_dialog,_npc_keyword_hit
    from mm_assist.life_execute.ui_logic import resolve_navigation,graph_node,is_craft_shell
    from mm_assist.life_execute.ui_nav import path_edges,locate_edge
    from mm_assist.platform.window import bring_to_foreground, focus_window

    if _steal_focus_allowed():
        focus_window(win.hwnd)
        time.sleep(0.12)
    for _round in range(8):
        if _steal_focus_allowed():
            bring_to_foreground(win.hwnd, retries=2, settle_s=0.06)
        check_abort()
        win, _img = _foreground_grab(cfg, win, settle_s=0.05 if not _steal_focus_allowed() else 0.25)
        retry = observe_network_retry(_img,win)
        if retry is not None:
            _click(win,*retry)
            time.sleep(1.2)
            release_mouse_buttons()
            continue
        if click_skip_dialog(win,[],_img):
            time.sleep(.55)
            release_mouse_buttons()
            continue
        end=_npc_keyword_hit(('結束對話','结束对话','之後再做'),_img,win=win)
        if end is not None:
            check_abort()
            if _click(win,end.cx,end.cy,hold_s=.12,method='sendinput') is False:return win
            time.sleep(.5)
            release_mouse_buttons()
            continue
        where = resolve_navigation(_img,native_only=True)
        node = graph_node(where.node)
        if node in {'main_hud','map_dunbarton'}:
            break
        if (node in {'inventory','facility','facility_recipe','craft_items','craft_item_recipe',
                     'system_menu','profile','life_grid','gather_skill','gather_detail','item_info',
                     'ingredient_guide','cash_shop','currency_wallet','overlay'}
                or is_craft_shell(where.node)):
            hops = path_edges(where.node,'main_hud')
            xy = (locate_edge(hops[0],_img,native_only=True,memory_view=where.mmml_view)
                  if hops else None)
            if not xy:return win
            check_abort()
            if _click(win,*xy) is False:return win
            time.sleep(.4)
            release_mouse_buttons()
            continue
        break
    release_mouse_buttons()
    return win


def _map_goto_once(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    region: str,
    npc: str,
    timeout_s: float,
    idle_abort_s: float,
    wait_arrive: bool = True,
) -> dict:
    """近距直达当前杜巴頓 NPC；远距先进入城镇。"""
    win = dismiss_pre_map_blockers(cfg, win)
    from mm_assist.nav.compat import in_production_mode, prefer_visible_clicks

    lean_open = prefer_visible_clicks() or in_production_mode()
    attempts = 1 if lean_open else 2
    for attempt in range(attempts):
        opened = open_map(cfg, win, settle=_map_ui_settle("open") if lean_open else .85,
                          skip_precheck=lean_open)
        lines = opened.lines
        b = opened.blob or _blob(lines)
        win, img = _foreground_grab(cfg, win, settle_s=.05 if lean_open else .25)
        current_map = _current_map_parameters(img, win)
        if current_map is not None:
            break
        if attempt + 1 < attempts:
            win = dismiss_pre_map_blockers(cfg, win)
    else:
        return {"ok": False, "stage": "open", "error": "未确认当前地图打开", "blob": b[:100]}
    lv = {"map_dunbarton": "town", "map_continent": "continent"}.get(current_map, "unknown")

    if current_map == "map_dunbarton":

        return _map_goto_npc_arrive(
            cfg,
            win,
            img=img,
            lines=lines,
            region=region,
            npc=npc,
            level=lv,
            timeout_s=timeout_s,
            idle_abort_s=idle_abort_s,
            wait_arrive=wait_arrive,
        )


    entered = continent_pixel_enter_dubarton(
        cfg, win, lines=lines, img=img, already_open=True
    )
    if not entered.get("ok"):
        return {
            "ok": False,
            "stage": str(entered.get("stage") or "continent"),
            "error": str(entered.get("error") or "大陆进杜巴失败"),
            "level": entered.get("level") or lv,
            "blob": b[:100],
            "continent": entered,
            "verified": False,
        }
    win = entered.get("win") or win
    win, img = _foreground_grab(cfg, win)
    current_map = _current_map_parameters(img, win)
    lv = {"map_dunbarton": "town", "map_continent": "continent"}.get(current_map, "unknown")
    lines, b = [], ""
    if current_map != "map_dunbarton":
        return {
            "ok": False,
            "stage": "continent_enter",
            "error": "拖点后仍非杜巴頓 town",
            "level": lv,
            "blob": b[:100],
            "continent": entered,
            "verified": False,
        }
    return _map_goto_npc_arrive(
        cfg,
        win,
        img=img,
        lines=lines,
        region=region,
        npc=npc,
        level=lv,
        timeout_s=timeout_s,
        idle_abort_s=idle_abort_s,
        wait_arrive=wait_arrive,
    )


def continent_pixel_enter_dubarton(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    lines: list[OcrLine] | None = None,
    img: np.ndarray | None = None,
    target_canon: str = "杜巴頓",
    already_open: bool = True,
) -> dict:
    from mm_assist.safety.input import release_mouse_buttons

    try:
        if not already_open:
            open_map(cfg, win, settle=1.0, skip_precheck=True)
        if not already_open or img is None:
            win, img = _grab_map_frame(cfg, win, settle_s=.05)
        lines = lines or []
        b = _blob(lines)

        def current_map_facts(frame):
            where = _current_map_observation(frame, win)
            return where, where.map_resource if where and where.node == 'map_continent' else ''

        current_map, world_resource = current_map_facts(img)
        for _ in range(2):
            if current_map is None or current_map.node != 'map' or _map_selection_key(current_map) is None:
                break
            before_key = _map_selection_key(current_map)
            win, lines, _ = click_ulara_and_read_map(cfg, win, lines)
            win, img = _grab_map_frame(cfg, win, settle_s=.04)
            current_map, world_resource = current_map_facts(img)
            if _map_selection_key(current_map) == before_key:
                break
        if current_map is not None and current_map.node == 'map_dunbarton':
            return {'ok': True, 'stage': 'already_town', 'level': 'town',
                    'blob': b[:100], 'win': win, 'error': None, 'near': 'current_map_dunbarton'}
        if not world_resource:
            return {'ok': False, 'stage': 'continent_region_stuck' if _map_selection_key(current_map) else 'continent_open',
                    'error': '未确认当前大陆地图', 'level': _native_map_level(current_map),
                    'blob': b[:100], 'win': win}
        from mm_assist.perception.process_sense import _memory_facility_button
        def result(ok,stage,error=None):
            return {'ok':ok,'stage':stage,'level':'town' if ok else _native_map_level(current_map),
                'blob':b[:100],'win':win,'error':error,'near':'memory','score':1. if ok else None}
        clicks=pans=0
        for _ in range(13):
            marker_deadline=time.monotonic()+_map_ui_settle('click')
            while True:
                check_abort();win=refresh_window(win)
                before=_map_target_view(win,place=target_canon,pan=True)
                win,img=_grab_map_frame(cfg,win,settle_s=0)
                current_map,resource=current_map_facts(img)
                if current_map is not None and current_map.node=='map_dunbarton':
                    return result(True,'continent_enter' if clicks else 'already_town')
                if resource!=world_resource:
                    if before:raise GuardError('当前大陆地图资源已变化，停止原生定位')
                    return result(False,'continent_enter' if clicks else 'continent_atlas_miss','当前大陆地图资源已变化')
                if before and before.get('selected_map_view')==current_map.map_view:
                    break
                if time.monotonic()>=marker_deadline:
                    return result(False,'continent_enter' if clicks else 'continent_atlas_miss','当前大陆标记未就绪')
                time.sleep(.08)
            hit=_memory_facility_button(None,before,target_canon,'',client_size=(win.width,win.height))
            point=hit['click_client'] if hit and hit.get('ok') else None
            if (point and .08*win.width<=point[0]<=.92*win.width
                    and .12*win.height<=point[1]<=.88*win.height):
                if clicks==2:return result(False,'continent_enter','点击后未确认杜巴頓城镇地图')
                x,y=point;check_abort()
                if _click_norm(win,x/win.width,y/win.height) is False:
                    return result(False,'guard','大陆标记输入被拒绝')
                clicks+=1;deadline=time.monotonic()+_map_ui_settle('click')
                while True:
                    check_abort();win,img=_grab_map_frame(cfg,win,settle_s=0)
                    current_map,resource=current_map_facts(img)
                    if current_map is not None and current_map.node=='map_dunbarton':
                        return result(True,'continent_enter')
                    if current_map is not None and resource!=world_resource:
                        return result(False,'continent_enter','点击后地图资源已变化')
                    if time.monotonic()>=deadline:break
                    time.sleep(.08)
                continue
            step=_map_pan_step(before,win)
            if step is None or pans==10:
                return result(False,'continent_atlas_miss','当前大陆标记没有可用位置')
            with timed_action('continent_native_pan',note=target_canon) as ctx:
                moved=_pan_map_marker(win,before,step,place=target_canon)
                if not moved['ok']:return {**moved,'win':win}
                pans+=1
                ctx.update(ok=True,note=f"{moved['progress']:.1f}")
        return result(False,'continent_enter','大陆定位操作预算已用尽')
    finally:
        release_mouse_buttons()


def _map_goto_npc_arrive(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    img: np.ndarray,
    lines: list[OcrLine],
    region: str,
    npc: str,
    level: str,
    timeout_s: float,
    idle_abort_s: float,
    wait_arrive: bool = True,
) -> dict:
    """正式复核杜巴頓城镇身份后，沿现有NPC定位与到站链继续。"""
    if _current_map_parameters(img, win) != 'map_dunbarton':
        return {
            "ok": False,
            "stage": "region",
            "error": "未确认当前杜巴頓城镇地图，拒点头像",
            "level": level,
            "blob": _blob(lines)[:100],
        }

    from mm_assist.nav.compat import timed_action

    click = town_pixel_click_npc(
        cfg,
        win,
        region=region,
        npc=npc,
    )
    if not click.get("ok"):
        return {
            "ok": False,
            "stage": str(click.get("stage") or "npc"),
            "error": str(click.get("error") or "town_pixel_click_npc failed"),
            "level": level,
            "in_town": True,
            "verified": False,
            "pixel": click,
        }

    win, img = _grab_map_frame(cfg, win, settle_s=0.)
    bb = ''
    goto = resolve_goto_click(lines, img, win, allow_fallback=False, npc=npc)
    with timed_action("step_verify_goto_btn", note="") as ctx:
        ctx["ok"] = bool(
            goto and (goto.kind == "green" or "前往" in (goto.text or ""))
        )
        if goto:
            ctx["note"] = f"{goto.kind}:{goto.text}"
    if not goto:
        return {
            "ok": False,
            "stage": "goto",
            "error": "当前NPC前往按钮未就绪",
            "level": level,
            "blob": bb[:120],
            "verified": False,
            "pixel": click,
            "card_ok": True,
        }

    with timed_action("green_travel", note=f"npc:{npc}") as gctx:
        gctx["ok"] = goto.kind == "green" or "前往" in (goto.text or "")
        gctx["note"] = f"{goto.kind}:{goto.text}@({goto.nx:.2f},{goto.ny:.2f})"
    _click_norm(win, goto.nx, goto.ny)

    time.sleep(_map_ui_settle("after_goto"))
    if not wait_arrive:
        return {
            "ok": True,
            "stage": "walking",
            "detail": "已点前往，到站等待不占用点击租约",
            "region": region,
            "npc": npc,
            "level": level,
            "verified": False,
            "pixel": click,
        }

    with timed_action("map_goto", note=f"npc_arrive:{npc}") as mctx:

        wait_timeout = timeout_s if idle_abort_s > 0 else 0.0
        ok, st, detail = wait_stop_then_dialog(
            cfg,
            win,
            timeout_s=wait_timeout if wait_timeout > 0 else 0.0,
            idle_abort_s=idle_abort_s,
            settle_s=0.0,
        )
        mctx["ok"] = bool(ok)
        mctx["note"] = detail or str(st)
    return {
        "ok": ok,
        "stage": "arrive",
        "state": st,
        "detail": detail,
        "region": region,
        "npc": npc,
        "level": level,
        "clicked": npc,
        "goto_kind": goto.kind,
        "in_town": True,
        "pixel": click,
    }
