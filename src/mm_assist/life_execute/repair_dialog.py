from __future__ import annotations

import logging
import math
import time
from contextvars import ContextVar
from typing import Any, Callable

import numpy as np

from mm_assist.config import ROOT, AppConfig
from mm_assist.nav.compat import timed_action
from mm_assist.platform.match import MatchHit
from mm_assist.platform.window import WindowInfo, refresh_window
from mm_assist.safety.input import click_client
from mm_assist.tool_repair import (
    REPAIR_ENTRY_DEBT,
    REPAIR_ENTRY_ICON_MISS,
    op_cancelled,
    plan_repair_dialog_entry,
    text_blob,
)

log = logging.getLogger(__name__)
_GOODBYE_ESCAPE_AT = ContextVar('npc_goodbye_escape_at', default=0.0)

POST_CLICK_UI_WAIT_S = 1.0
REPAIR_SKIP_REVEAL_MAX = 2

DIALOG_REPAIR_ENTRY: tuple[str, ...] = ("修理", "修復", "修复", "維修", "维修")
_DIALOGUE_CHROME=frozenset({'SkipCircleUIState','DialogueHistoryButtonUIState'})


def _peek_dialog_active() -> bool | None:
    try:
        from mm_assist.memory.readers.scene import Il2CppSceneReader

        rdr = Il2CppSceneReader()
        try:
            ms = rdr.read(allow_scan=False)
        finally:
            rdr.close()
        if ms is None:
            return None
        return bool(ms.dialog_active) if ms.dialog_active is not None else None
    except Exception:
        return None


def _snap_frame(cfg: AppConfig, win: WindowInfo) -> tuple[WindowInfo, Any, list]:
    win,img=_grab_frame(cfg,win)
    return win,img,[]


def _grab_frame(cfg: AppConfig, win: WindowInfo) -> tuple[WindowInfo, Any]:
    from mm_assist.life_plan.game_stop import ClientGeometry
    win = refresh_window(win) or win
    return win, ClientGeometry((win.height,win.width))


def _npc_keyword_view(win=None):
    from mm_assist.memory.process import pid_from_hwnd
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader,DIALOGUE_NAMES,SKIP_BUTTON_NAME
    reader=shared_ui_stack_reader();read=getattr(reader,'read_dialogue_ui',None)
    if read is None:return None
    before=reader.read(force=True)
    allowed=DIALOGUE_NAMES|_DIALOGUE_CHROME|{SKIP_BUTTON_NAME,'HudUIStepState','TutorialTooltipUIState','SizeAdjustmentSender'}
    if not before.ready or before.error or not set(before.names)<=allowed:return None
    native=read();after=reader.read(force=True)
    if (not isinstance(native,dict) or native.get('error') or native.get('diagnostic_only')
            or native.get('profile')!='npc_keywords' or native.get('present') is not True
            or not after.ready or after.error or before.names!=after.names or not before.process_identity
            or native.get('game_pid')!=before.process_identity.get('pid')
            or before.process_identity!=after.process_identity or before.process_identity!=native.get('process_identity')
            or any(not -.05<=time.time()-snap.sampled_ts<=1.5 for snap in (before,after))):return None
    identity=native.get('identity')
    if (not isinstance(identity,(list,tuple)) or len(identity)!=7 or type(identity[5]) is not int or identity[5]<1
            or any(type(identity[i]) is not int or identity[i]<0x10000 for i in (0,1,2,3,4,6))):return None
    if win is not None and pid_from_hwnd(win.hwnd)!=native.get('game_pid'):return None
    return native


def _npc_keyword_hit(labels, img=None, *, win=None):
    from mm_assist.perception.process_sense import _memory_facility_button
    size=(win.width,win.height) if win is not None else tuple(reversed(img.shape[:2])) if hasattr(img,'shape') else None
    if size is None:return None
    native=_npc_keyword_view(win)
    if native is None:return None
    labels=[label for label in labels if label in native.get('models',()) and label in native.get('buttons',{})]
    if len(labels)!=1:return None
    hit=_memory_facility_button(None,native,labels[0],'',client_size=size)
    if not hit or not hit.get('ok'):return None
    x,y=hit['click_client']
    return MatchHit(score=1.,cx=x,cy=y,**hit['bbox'])


def _repair_keyword_hit(img=None, *, win=None):
    return _npc_keyword_hit(DIALOG_REPAIR_ENTRY,img,win=win)


def locate_repair_entry_click(win, lines, img):
    hit=_repair_keyword_hit(img,win=win)
    return (hit.cx,hit.cy,'修理') if hit is not None else None


def _wait_repair_entry(win, lines, img, timeout_s=3.):
    deadline=time.monotonic()+timeout_s
    for _ in range(20):
        if op_cancelled() or time.monotonic()>deadline:return None
        point=locate_repair_entry_click(win,lines,img)
        if op_cancelled() or time.monotonic()>deadline:return None
        if point is not None:return point
        time.sleep(.15)
    return None


def _hud_menu_xy(frame) -> tuple[int, int] | None:
    from mm_assist.life_execute.ui_nav import _hud_xy
    return _hud_xy(frame,'menu',root=ROOT)


def npc_goodbye_visible(frame) -> bool:
    return locate_npc_goodbye_click(frame) is not None


def npc_end_dialog_visible(frame):
    return find_end_dialog_btn(frame) is not None


def npc_dialog_visible(frame) -> bool:
    """The ready HUD shell can still contain the repair menu or goodbye."""
    return npc_end_dialog_visible(frame) or npc_goodbye_visible(frame)


def locate_npc_goodbye_click(frame=None, *, win=None) -> tuple[int, int] | None:
    from mm_assist.perception.game_frame import get_frame
    from mm_assist.perception.process_sense import _memory_facility_button
    from mm_assist.safety.input import _FOREGROUND_INPUT_WINDOW
    win = win or _FOREGROUND_INPUT_WINDOW.get()
    if win is None:
        current = get_frame()
        if current is None:return None
        win = current.to_window()
    win = refresh_window(win)
    from mm_assist.life_plan.game_stop import ClientGeometry
    if frame is not None and (not isinstance(frame, (np.ndarray,ClientGeometry)) or frame.shape[:2] != (win.height, win.width)
            or isinstance(frame,ClientGeometry) and len(frame.shape)!=2):
        return None
    native = _repair_control_view(win, 'npc_goodbye')
    if not native or native.get('src') != 'unity_prefab' or native.get('owner_kind') != 'current_npc_goodbye_dialogue':return None
    after = refresh_window(win)
    if (win.hwnd, win.width, win.height) != (after.hwnd, after.width, after.height):return None
    hit = _memory_facility_button(None, native, '關閉告別對話', '', client_size=(win.width, win.height)) if native else None
    return tuple(hit['click_client']) if hit and hit.get('ok') else None


def wait_hud_after_npc_dismiss(click, grab, sleep_fn=None, *, timeout_s=6.0,
                              verify_hud=None, continuous=False, cancelled=None,
                              win=None) -> bool:
    """告别页中央点按→等一秒验页；两次后脱困，再认页循环。"""
    sleeper = sleep_fn or time.sleep
    grabber = grab
    if grabber is None:
        return False
    clicked = False
    engaged = False
    after_escape = _GOODBYE_ESCAPE_AT.get()
    recovering = bool(after_escape)
    failure_saved = False
    final_read = False
    from mm_assist.safety.autofarm_gates import apply_stage_verify, stage_click
    stage = 'npc_goodbye_dismiss'
    deadline = time.monotonic() + max(0.0, timeout_s)
    def stopped():
        from mm_assist.safety.input import check_abort
        from mm_assist.safety.lease import current_lease, in_test_mode
        check_abort()
        lease = current_lease() if in_test_mode() else None
        return (op_cancelled() or (in_test_mode() and (lease is None or not lease.alive()))
                or (cancelled is not None and cancelled()))

    def wait(seconds):

        remaining = seconds
        while remaining > 1e-8:
            if stopped():
                return False
            step = min(.1, remaining)
            sleeper(step)
            remaining -= step
        return not stopped()

    attempt = -1
    while True:
        attempt += 1
        if stopped():
            return False
        if not (continuous and engaged) and (attempt >= 24 or time.monotonic() >= deadline):
            if not clicked or final_read:
                return False


            final_read = True
        last = grabber()
        if stopped():
            return False
        if last is None:
            if final_read:
                return False
            sleeper(0.25)
            continue
        if _repair_keyword_hit(last) is not None:
            if final_read:
                return False
            sleeper(0.25)
            continue
        if _hud_menu_xy(last) is not None:
            verified = verify_hud is None or verify_hud(last)
            if stopped():
                return False
            if verified:
                apply_stage_verify(stage, True)
                apply_stage_verify('npc_end_dialog', True)
                _GOODBYE_ESCAPE_AT.set(0.0)
                return True
        if final_read:
            return False
        xy = locate_npc_goodbye_click(last, win=win)
        if xy is not None:
            engaged = True
        if recovering:


            if xy is not None and after_escape:
                from mm_assist.life_execute.ui_logic import resolve_navigation
                where = resolve_navigation(last)
                stamp = float(where.stack_sampled_ts or 0)
                if stopped():
                    return False
                if (where.node == 'dialog' and where.stack_ready
                        and after_escape < stamp <= time.time()
                        and time.time() - stamp <= 3 and time.time() - after_escape >= 2):
                    apply_stage_verify(stage, True)
                    _GOODBYE_ESCAPE_AT.set(0.0)
                    recovering, after_escape, clicked = False, 0.0, False
                    from mm_assist.life_plan.execution_records import phase
                    phase('关闭NPC告别：脱困后重新认页，继续中央点击')
                    continue
            from mm_assist.life_execute.ui_recover import recover_once
            from mm_assist.safety.input import _FOREGROUND_INPUT_WINDOW
            def dispatched(stamp):
                nonlocal after_escape
                after_escape = stamp
                _GOODBYE_ESCAPE_AT.set(stamp)


            recovery_win = win if win is not None else _FOREGROUND_INPUT_WINDOW.get()
            result = recover_once('npc_goodbye_unverified', win=recovery_win, grab=grabber,
                sleep_fn=sleeper, cancelled=stopped, after_input_at=after_escape,
                on_dispatch=dispatched)
            if stopped():
                return False
            after_escape = float(result.get('sent_at') or after_escape)
            _GOODBYE_ESCAPE_AT.set(after_escape)
            if not result.get('ok') and not result.get('waiting') and not after_escape:
                return False
            if not wait(.25):
                return False
            continue
        if xy is not None:
            if stopped() or (not continuous and time.monotonic() >= deadline):
                return False
            sent = stage_click(stage, click, *xy)
            if sent is None:
                if continuous:
                    if not failure_saved:


                        from mm_assist.life_plan.anomalies import cache_fail_shot, log_life_anomaly
                        from mm_assist.life_plan.controller import get_controller
                        try:
                            shot = cache_fail_shot(win, frame=last, tag='npc_goodbye_cycle')
                            state = get_controller()
                            item = state.current
                            log_life_anomaly(plan_title=item.title if item else '',
                                plan_id=item.id if item else '', tag='npc_goodbye_cycle',
                                extra=f'两次中央点击后仍未关闭；坐标={xy}；原图={shot}',
                                run_started_at=state.life_started_at)
                        except Exception:
                            pass
                        failure_saved = True
                    from mm_assist.life_plan.execution_records import phase
                    phase('关闭NPC告别：两次中央点击未关闭，执行脱困')
                    recovering = True
                    continue
                return False
            if not sent:
                return False
            clicked = True
            from mm_assist.life_plan.execution_records import phase
            phase('关闭NPC告别：已点客户区中央，等一秒后验页', kind='page_wait')
            if not wait(1.0):
                return False
            continue
        sleeper(0.25)
    return False


def dismiss_world_npc_menu(click, frame, *, grab=None, sleep_fn=None,
                           continuous=False, cancelled=None, verify_hud=None) -> bool:
    """栈认成主界面时，奈麗絲六钮仍盖住菜单。点結束對話，不点铁砧。"""
    if op_cancelled() or grab is None or not npc_end_dialog_visible(frame):
        return False
    hit = find_end_dialog_btn(frame)
    if hit is None or op_cancelled():
        return False
    from mm_assist.safety.autofarm_gates import stage_click

    if not stage_click('npc_end_dialog', click, hit.cx, hit.cy):
        return False
    return wait_hud_after_npc_dismiss(click, grab, sleep_fn=sleep_fn,
                                    continuous=continuous, cancelled=cancelled,
                                    verify_hud=verify_hud)


def click_skip_dialog(win, lines, img, *, max_ny=.30):
    return _click_repair_control(win,'repair_skip')


def _has_skip_dialog(img, lines, win):
    return _repair_control_view(win,'repair_skip') is not None


def find_end_dialog_btn(img: np.ndarray | None, *, win=None) -> MatchHit | None:
    return _npc_keyword_hit(('結束對話','结束对话'),img,win=win)


def click_end_dialog(win: WindowInfo, img: np.ndarray | None) -> str | None:
    btn = find_end_dialog_btn(img,win=win)
    if btn is None or op_cancelled():
        return None
    from mm_assist.safety.autofarm_gates import stage_click
    if not stage_click('npc_end_dialog',
                       lambda x,y: click_client(win,x,y,method='sendinput',refocus=True,hold_s=.08),
                       btn.cx, btn.cy):
        return None
    return "結束對話按钮"


def _wait_and_end_dialog(cfg: AppConfig, win: WindowInfo, *, timeout_s=6.0):
    """Result/menu animation is read-only; recognize and dispatch end once."""
    deadline = time.monotonic() + max(0.0, timeout_s)
    for _ in range(24):
        if op_cancelled() or time.monotonic() >= deadline:
            return win, None
        win, img = _grab_frame(cfg, win)
        if op_cancelled() or time.monotonic() >= deadline:
            return win, None
        if find_end_dialog_btn(img) is not None:
            return win, click_end_dialog(win, img)
        time.sleep(.25)
    return win, None


def _paired_repair_view(first,second,profile):
    if first==second:return first
    if profile!='repair_all' or not isinstance(first,dict) or not isinstance(second,dict):return None
    label='全部修理';a=first.get('buttons',{});b=second.get('buttons',{})
    if not isinstance(a,dict) or not isinstance(b,dict):return None
    if set(a)!={label} or set(b)!={label}:return None
    a=a[label];b=b[label]
    if not isinstance(a,dict) or not isinstance(b,dict):return None
    if any(hit.get('present') is not True or hit.get('usable') is not True for hit in (a,b)):return None
    ra=a.get('rect');rb=b.get('rect')
    if any(not isinstance(rect,(list,tuple)) or len(rect)!=4
            or any(type(v) not in (int,float) or not math.isfinite(v) for v in rect)
            or min(rect[2:])<4 for rect in (ra,rb)):return None
    if ({**first,'buttons':{label:{**a,'rect':None}}}
            !={**second,'buttons':{label:{**b,'rect':None}}}):return None
    if any(abs(ra[i]+ra[i+2]/2-rb[i]-rb[i+2]/2)>.5 for i in (0,1)):return None
    x=max(ra[0],rb[0]);y=max(ra[1],rb[1])
    box=[x,y,min(ra[0]+ra[2],rb[0]+rb[2])-x,min(ra[1]+ra[3],rb[1]+rb[3])-y]
    if min(box[2:])<4:return None
    return {**second,'buttons':{label:{**b,'rect':box}},'geometry_pair':[ra,rb]}


def _repair_control_view(win,profile='repair_all',*,evidence=None):
    from mm_assist.memory.client_build import identity_observation,BuildRejected
    try:
        with identity_observation():
            return _read_repair_control_view(win,profile,evidence=evidence)
    except BuildRejected:return None


def _read_repair_control_view(win,profile='repair_all',*,evidence=None):
    from mm_assist.memory.process import pid_from_hwnd
    from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader,DIALOGUE_NAMES,REPAIR_NAMES
    from mm_assist.memory.readers.repair_ui import PROFILES
    if profile not in PROFILES:return None
    kind,label=PROFILES[profile]
    reader=shared_ui_stack_reader()
    method=('read_npc_goodbye_ui' if profile=='npc_goodbye' else 'read_attendance_skip_ui' if profile in ('attendance_skip','attendance_confirm') else 'read_attendance_intro_ui' if profile=='attendance_intro' else 'read_repair_intro_ui' if profile=='repair_intro'
            else 'read_repair_all_ui' if profile in ('repair_all','repair_confirm') else 'read_repair_ui')
    read=getattr(reader,method,None)
    if read is None:return None
    before=reader.read(force=True)
    required={kind,'SkipButtonUIState'} if profile=='repair_skip' else {kind}
    allowed=REPAIR_NAMES|DIALOGUE_NAMES|{row[0] for row in PROFILES.values()}|{
        'EquipmentRepairUIState','HudUIStepState','SkipButtonUIState','TutorialTooltipUIState','SizeAdjustmentSender'}
    if profile in ('repair_skip','repair_intro','attendance_intro','attendance_skip'):allowed|=_DIALOGUE_CHROME
    if profile=='npc_goodbye':allowed|={'DialogueHistoryButtonUIState'}
    if profile=='attendance_skip':allowed|={'AttendanceDailyRewardUIState'}
    if profile=='attendance_confirm':allowed|={'AttendanceDailySkipResultUIState'}
    if profile in ('repair_equipped','repair_all','repair_confirm'):allowed|={'ItemListPanelUIState'}
    if (not before.ready or before.error or not required.intersection(before.names)
            or not set(before.names)<=allowed):return None
    options={'evidence':evidence} if profile.startswith('attendance_') and evidence is not None else {}
    first=read(win.width,win.height,**options)
    if (profile in ('repair_all','repair_confirm') and isinstance(first,dict)
            and first.get('profile')==profile and first.get('present') is True):
        time.sleep(.08)
    second=read(win.width,win.height,**options);after=reader.read(force=True)
    first=_paired_repair_view(first,second,profile)
    if (not isinstance(first,dict) or first.get('profile')!=profile
            or first.get('present') is not True or not after.ready or after.error or before.names!=after.names
            or not before.process_identity or before.process_identity!=after.process_identity
            or before.process_identity!=first.get('process_identity') or pid_from_hwnd(win.hwnd)!=first.get('game_pid')
            or any(not -.05<=time.time()-snap.sampled_ts<=1.5 for snap in (before,after))):return None
    identity=first.get('identity')
    if (not isinstance(identity,(list,tuple)) or len(identity)!=7
            or any(type(p) is not int or p<0x10000 for p in identity)):return None
    return first


def _click_repair_control(win,profile,*,wait_s=0.,is_active=None):
    from mm_assist.memory.readers.repair_ui import PROFILES
    from mm_assist.perception.process_sense import _memory_facility_button
    label=PROFILES[profile][1];deadline=time.monotonic()+wait_s
    for _ in range(20 if wait_s else 1):
        if op_cancelled() or (wait_s and time.monotonic()>deadline):return None
        native=_repair_control_view(win,profile)
        hit=_memory_facility_button(None,native,label,'',client_size=(win.width,win.height)) if native else None
        if op_cancelled() or (is_active is not None and not is_active()) or (wait_s and time.monotonic()>deadline):return None
        if hit and hit.get('ok'):
            if profile=='repair_intro' or profile.startswith('attendance_'):
                from mm_assist.safety.autofarm_gates import stage_click,apply_stage_verify,_BEFORE_DOWN_ERRORS
                if profile.startswith('attendance_'):
                    from mm_assist.life_plan.controller import _latest_daily_reset
                    from mm_assist.life_execute.attendance import _phase_key
                    stage=f'daily_{profile}:{_latest_daily_reset(time.time())}:{_phase_key(native)}'
                else:stage='npc_repair_intro'
                try:
                    sent=stage_click(stage,lambda x,y:click_client(win,x,y,method='sendinput',refocus=True,hold_s=.10) is not False,
                        *hit['click_client'])
                except Exception as exc:
                    if not isinstance(exc,RuntimeError) or str(exc).split(':',1)[0] not in _BEFORE_DOWN_ERRORS:
                        apply_stage_verify(stage,False)
                    raise
                if not sent:return None
                apply_stage_verify(stage,False)
            else:
                if profile in ('repair_equipped','repair_all'):
                    from mm_assist.safety.autofarm_gates import apply_stage_verify
                    apply_stage_verify('npc_repair_intro',True)
                if click_client(win,*hit['click_client'],method='sendinput',refocus=True,hold_s=.10) is False:return None
            return label
        if wait_s:time.sleep(.15)
    return None


def handle_life_dialog_skip(win, state):
    from mm_assist.life_plan.controller import get_controller, set_current_action
    from mm_assist.life_execute.ui_act import pump_aborted
    from mm_assist.safety.input import foreground_input_scope
    from mm_assist.safety.lease import in_production_mode, in_test_mode, production_mode

    if (win is None or not getattr(win, 'hwnd', 0)
            or not state.running or state.paused or state.current is None):
        return False
    native = _repair_control_view(win, 'repair_skip')
    if native is None:
        return False
    def active():
        current = get_controller()
        return (current.running and not current.paused and current.current == state.current
                and current.life_started_at == state.life_started_at and not pump_aborted())
    if not active():
        return True
    own_production = not in_test_mode() and not in_production_mode()
    try:
        if own_production:
            production_mode(True)
        with foreground_input_scope(win.hwnd, win=win):
            sent = _click_repair_control(win, 'repair_skip', is_active=active)
        if active():
            set_current_action('已点击跳过对话，等待画面变化' if sent
                               else '等待跳过对话按钮可用，保留当前计划',
                               run_started_at=state.life_started_at)
        return True
    finally:
        if own_production:
            production_mode(False)


def click_full_repair_button(win, lines, *, img=None):
    with timed_action('click_full_repair') as ctx:
        hit=_click_repair_control(win,'repair_all');ctx['ok']=bool(hit)
        return hit


def click_confirm_repair(win,lines,img=None):
    return _click_repair_control(win,'repair_confirm',wait_s=3.)


def _wait_repair_equipped(win, *, advance_intro=False):
    deadline=time.monotonic()+3.
    intro_attempted=False
    for _ in range(20):
        if op_cancelled() or time.monotonic()>deadline:return False
        ready=_repair_control_view(win) is not None
        if time.monotonic()>deadline:return False
        if ready:return True
        if advance_intro and not intro_attempted and _repair_control_view(win,'repair_intro') is not None:
            intro_attempted=True
            if not _click_repair_control(win,'repair_intro'):return False
        time.sleep(.15)
    return False


def _advance_repair_intro(win,out):
    advanced=_click_repair_control(win,'repair_intro')
    if advanced:out['advanced']=advanced
    if advanced and _wait_repair_equipped(win):return True
    out.update(stage='cancel' if op_cancelled() else 'equipped',
        error='已停止操作' if op_cancelled() else '等待修理台词推进后显示已配戴按钮',waiting_native=True)
    return False


def _wait_leave_dialog(cfg: AppConfig, win: WindowInfo, *, timeout_s: float = 6.0,
                       away_clicks: int = 3, continuous: bool = False) -> tuple[WindowInfo, bool]:
    from mm_assist.life_execute.ui_logic import resolve_navigation

    def grab():
        nonlocal win
        win, img = _grab_frame(cfg, win)
        return img

    def click(x, y):
        return bool(click_client(win, x, y, method='sendinput', refocus=True, hold_s=.06))


    def verified_hud(frame):
        from mm_assist.memory.readers.ui_stack import shared_ui_stack_reader

        where = resolve_navigation(frame, reader=shared_ui_stack_reader(),native_only=True)
        if op_cancelled():
            return False
        age = time.time() - float(where.stack_sampled_ts or 0)
        return (where.node == 'main_hud'
                and where.stack_ready and -.5 <= age <= 3)

    _ = away_clicks
    from mm_assist.life_execute.ui_act import pump_aborted
    left = wait_hud_after_npc_dismiss(click, grab, timeout_s=timeout_s,
                                    verify_hud=verified_hud, continuous=continuous,
                                    win=win, cancelled=pump_aborted)
    return win, left


def run_repair_dialog_chain(cfg: AppConfig, win: WindowInfo, **_k: Any) -> tuple[WindowInfo, dict]:
    win,out=_repair_dialog_chain_once(cfg,win,lines=_k.get('lines'),img=_k.get('img'),
        on_action_issued=_k.get('on_action_issued'),on_progress=_k.get('on_progress'))
    return win,out


def _repair_dialog_chain_once(
    cfg: AppConfig,
    win: WindowInfo,
    *,
    lines: list | None = None,
    img: np.ndarray | None = None,
    on_action_issued: Callable[[], None] | None = None,
    on_progress: Callable[[str], None] | None = None,
) -> tuple[WindowInfo, dict]:
    out: dict = {"ok": False, "stage": "dialog"}

    def progress(message: str) -> None:
        log.info('repair progress: %s', message)
        if on_progress is not None:
            try:
                on_progress(message)
            except Exception:
                log.debug('repair progress callback failed', exc_info=True)

    if op_cancelled():
        out["error"] = "已停止操作"
        out["stage"] = "cancel"
        return win, out
    if lines is None or img is None:
        win, img, lines = _snap_frame(cfg, win)
    try:
        from mm_assist.platform.window import focus_window

        focus_window(win.hwnd, force=True)
        time.sleep(0.12)
        win = refresh_window(win) or win
    except Exception:
        pass

    if _repair_control_view(win,'repair_confirm') is not None:
        out['resumed_confirmation']=True
        return _confirm_repair_tail(cfg,win,lines,img,out,on_action_issued=on_action_issued,progress=progress)

    skip_attempted = False
    dlg_open = _peek_dialog_active()
    if _repair_control_view(win,'repair_intro') is not None:
        if not _advance_repair_intro(win,out):return win,out

    def _entry_plan():
        equipped = _repair_control_view(win) is not None
        return plan_repair_dialog_entry(
            arrived=True, dialog_open=dlg_open, has_skip=_has_skip_dialog(img, lines, win),
            has_repair_icon=_repair_keyword_hit(img,win=win) is not None,
            has_repair_ocr=False, has_equipped_icon=equipped, skip_attempted=skip_attempted)

    plan = _entry_plan()
    if plan.get("op") == "skip_then_find_entry":
        for _si in range(REPAIR_SKIP_REVEAL_MAX):
            if op_cancelled():
                out["error"] = "已停止操作"
                out["stage"] = "cancel"
                return win, out
            skip = click_skip_dialog(win, lines, img, max_ny=0.45)
            skip_attempted = True
            out["skipped"] = skip
            time.sleep(POST_CLICK_UI_WAIT_S)
            win, img, lines = _snap_frame(cfg, win)
            dlg_open = _peek_dialog_active()
            plan = _entry_plan()
            if plan.get("op") != "skip_then_find_entry" or not skip:
                break

    if op_cancelled():
        out["error"] = "已停止操作"
        out["stage"] = "cancel"
        return win, out

    if plan.get("op") != "click_equipped":
        loc = _wait_repair_entry(win, lines, img)
        if op_cancelled():
            out.update(stage='cancel',error='已停止操作')
            return win,out
        entry = None
        if loc is not None:
            if click_client(win, loc[0], loc[1], method="sendinput", refocus=True, hold_s=0.08) is False:
                out.update(stage='entry',error='修理入口点击未发出')
                return win,out
            entry = loc[2]
        out["entry"] = entry
        if not entry:
            miss = plan_repair_dialog_entry(arrived=True, dialog_open=dlg_open, skip_attempted=True)
            out["error"] = '等待修理入口可用'
            out["stage"] = "entry"
            out["waiting_native"] = True
            out["fail_tag"] = str(miss.get("fail_tag") or REPAIR_ENTRY_ICON_MISS)
            out["debt"] = str(miss.get("debt") or REPAIR_ENTRY_DEBT)
            return win, out
        time.sleep(0.45)
        win, img, lines = _snap_frame(cfg, win)
        has_eq = _repair_control_view(win) is not None
        if not has_eq:
            skip2 = click_skip_dialog(win, lines, img, max_ny=0.30)
            if skip2:
                out["skipped"] = out.get("skipped") or skip2
                time.sleep(0.50)
                win, img, lines = _snap_frame(cfg, win)
                has_eq = _repair_control_view(win) is not None
        if not has_eq:
            if _repair_control_view(win,'repair_intro') is not None:
                if not _advance_repair_intro(win,out):return win,out
                has_eq=True
            else:
                has_eq=_wait_repair_equipped(win,advance_intro=True)
            if op_cancelled():
                out.update(stage='cancel',error='已停止操作')
                return win,out
            if not has_eq:
                out.update(stage='equipped',error='等待全部修理按钮可用',waiting_native=True)
                return win,out

    hit = click_full_repair_button(win, lines, img=img)
    if not hit:
        win, img, lines = _snap_frame(cfg, win)
        hit = click_full_repair_button(win, lines, img=img)
    out["equipped"] = hit
    if not hit:
        out["stage"] = "equipped"
        out["error"] = "全部修理按钮未找到"
        out["blob_sample"] = text_blob(lines)[:160]
        return win, out

    return _confirm_repair_tail(cfg,win,lines,img,out,on_action_issued=on_action_issued,progress=progress)


def _confirm_repair_tail(cfg,win,lines,img,out,*,on_action_issued,progress):
    time.sleep(POST_CLICK_UI_WAIT_S)
    win, img, lines = _snap_frame(cfg, win)
    confirm = click_confirm_repair(win,lines,img)
    out["confirm"] = confirm
    if not confirm:
        out["stage"] = "confirm"
        out["error"] = "确认修理绿钮未找到"
        out["blob_sample"] = text_blob(lines)[:160]
        return win, out

    if on_action_issued is not None:
        on_action_issued()
    time.sleep(POST_CLICK_UI_WAIT_S)
    progress('⑤ 結束對話…')
    win, ended = _wait_and_end_dialog(cfg, win)
    out["ended"] = ended
    if not ended:
        out["stage"] = "end"
        out["error"] = "结束对话完整文字未确认或输入未发出"
        return win, out

    progress('⑥ 離開對話…')
    win, left = _wait_leave_dialog(cfg, win, timeout_s=6.0, continuous=True)
    out["dlg_left"] = left
    if not left:
        out["ok"] = False
        out["stage"] = "leave_dialog"
        out["error"] = "结束对话后 dlg 未归 0"
        return win, out
    out["ok"] = True
    out["stage"] = "done"
    return win, out
