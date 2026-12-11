"""生活流程的停止弹窗、网络提示与重试等待。"""
from __future__ import annotations

from contextvars import ContextVar
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
import json
import logging
import re
import time

import cv2
import numpy as np

_WATCH = ContextVar('life_game_stop_watch', default=None)
_LOCATED_RESULT = ContextVar('life_network_located_result', default=None)
_NATIVE_TARGET = ContextVar('life_network_native_target', default=None)
LABELS = {'runtime': '遊戲已執行過久，請重新啟動遊戲',
          'disconnect': '與遊戲伺服器的連線已中斷',
          'unrecoverable': '遊戲發生無法繼續的錯誤'}
FRAME_WAIT_S = 2.0
FRAME_WAIT_SAMPLES = 24
NATIVE_READ_WAIT_S = .35
NATIVE_READ_WAIT_SAMPLES = 3
_FRAME_FAILURE = None
_INPUT_SENT_KEYS = set()


def _network_retry_point(frame,win):
    from mm_assist.perception.network_retry import observe_network_retry
    return observe_network_retry(frame,win)


class FrameUnavailable(ValueError):
    pass


class NativeReadBusy(FrameUnavailable):
    pass


class NativeSessionChanged(Exception):
    pass


def native_read_error(context,error):
    kind=(NativeSessionChanged if error=='client_session_changed' else
          NativeReadBusy if error in {'reader_busy','heap_read_busy','budget:recheck','budget/address','typeinfo_unready'}
          or re.fullmatch(r'(?:changed|unreadable:recheck):0x[0-9a-f]+/[1-9]\d*|unreadable 0x[0-9a-f]+ size=[1-9]\d*',error)
          else FrameUnavailable)
    return kind(context+error)


def note_input_dispatched():
    watch = _WATCH.get()
    if watch is not None:
        watch.input_count += 1
        _INPUT_SENT_KEYS.add((watch.state.life_started_at, watch.state.current.id))


def native_input_checkpoint():
    watch = _WATCH.get()
    return (watch, watch.input_count) if watch is not None else (None, 0)


def unissued_native_read_error(checkpoint):
    watch, count = checkpoint
    if (watch is not None and watch is _WATCH.get() and watch.stopped and watch.input_count == count
            and isinstance(getattr(watch, 'observation_failure', None), NativeReadBusy)):
        return str(watch.observation_failure)
    return ''


def _native_stop_fact():
    from mm_assist.perception.network_toast import read_alert_windows
    watch=_WATCH.get()
    fact=read_alert_windows(watch.win if watch else None,stop=True)
    if watch:watch.stop_view=fact
    return fact


def detect_game_stop(frame) -> tuple[str,...]:
    shape=getattr(frame,'shape',())
    if len(shape)<2 or any(type(v) is not int or not 240<=v<=16384 for v in shape[:2]):
        raise FrameUnavailable('game stop frame unavailable')
    from mm_assist.memory.readers.mmml_windows import FATAL_TAG
    def identify(texts):
        text=re.sub(r'<[^>]*>|\s+','', ''.join(texts))
        return [key for key,clauses in [('runtime',('遊戲已執行過久','請重新啟動遊戲')),
            ('disconnect',('與遊戲伺服器的連線已中斷',))] if all(clause in text for clause in clauses)]
    fact=_native_stop_fact();found=set()
    for row in fact['windows']:
        if row['root_tag']==FATAL_TAG and row['visible']:
            found.update(identify((row.get('error_texts') or {}).values()) or ['unrecoverable'])
    for row in fact['popups']:found.update(identify([row['title'],row['message']]))
    return tuple(key for key in LABELS if key in found)


@dataclass(frozen=True)
class ClientGeometry:
    shape: tuple[int,int]

    @property
    def size(self):
        return self.shape[0]*self.shape[1] if len(self.shape)==2 else 0


def sample_client(win, *, grab=None, native_only=True):
    if grab is not None:
        return grab()
    if win is None:
        return None
    if native_only:
        from mm_assist.platform.window import refresh_window
        current=refresh_window(win)
        return ClientGeometry((current.height,current.width))
    from mm_assist.platform.capture import grab_client
    return grab_client(win)


def _capture(cfg,win):
    from mm_assist.perception.game_frame import ensure_game_frame
    area=ensure_game_frame(cfg,win,persist=False)
    return ClientGeometry((area.height,area.width))


def _capture_evidence(cfg,win):
    from mm_assist.perception.game_frame import ensure_game_frame
    from mm_assist.nav.map_atlas import _grab_navigation_client
    frame = ensure_game_frame(cfg,win,persist=False)
    image = _grab_navigation_client(cfg,frame.to_window())
    if image.shape[:2] != (frame.height,frame.width):
        raise ValueError('game stop client size changed')
    return image


class GameStopWatch:
    def __init__(self,cfg,win,state):
        self.cfg,self.win,self.state = cfg,win,state
        self.stopped = False
        self.checked = float('-inf')
        self.network_wait_s = 0.0
        self.network_wait_started = None
        self.network_after_frame = None
        self.network_cleared_at = None
        self.retry_point = None
        self.input_count = 0

    def active(self):
        from mm_assist.life_plan.controller import get_controller
        from mm_assist.tool_repair import op_cancelled
        from mm_assist.safety.lease import cancel_requested
        if op_cancelled() or cancel_requested():
            return False
        current = get_controller()
        return (current.running and not current.paused
                and current.life_started_at == self.state.life_started_at
                and current.current == self.state.current)

    def _retry_allowed(self):
        from mm_assist.safety.lease import in_test_mode, current_lease
        lease = current_lease() if in_test_mode() else None
        return self.active() and (not in_test_mode() or lease is not None and lease.alive())

    def _retry_note(self,frame,tag,extra):
        from mm_assist.life_plan import anomalies
        from mm_assist.platform.capture import save_capture
        try:
            if not isinstance(frame,np.ndarray):frame=_capture_evidence(self.cfg,self.win)
            shot = save_capture(frame,anomalies.ROOT/anomalies.SHOT_REL,prefix='network_retry')
        except (OSError,ValueError,RuntimeError,cv2.error):
            shot = '截圖保存失敗'
        anomalies.log_life_anomaly(plan_title=self.state.current.title,plan_id=self.state.current.id,
            kind=self.state.current.kind,tag=tag,stage='network_retry',
            extra=f'{extra}；原图={shot}',run_started_at=self.state.life_started_at)

    def _retry_network(self,frame):
        from mm_assist.perception.network_retry import WAIT_S
        from mm_assist.life_plan.controller import set_current_action, observe_action_completion
        from mm_assist.life_plan.action_finish import StpSample
        from mm_assist.safety.input import click_client, release_mouse_buttons, foreground_input_scope
        from mm_assist.safety.lease import in_test_mode, in_production_mode, production_mode
        from mm_assist.nav.compat import production_click_method
        from mm_assist.safety.autofarm_gates import stage_click, apply_stage_verify

        release_mouse_buttons()
        observe_action_completion(StpSample(None,0,0,False),now=time.monotonic(),
            item_id=self.state.current.id,run_started_at=self.state.life_started_at)
        if not self._retry_allowed():
            return
        self._retry_note(frame,'network_retry_wait','偵測「網路連線狀態不穩定」；每5秒核對原生彈窗並重試，直到彈窗消失')
        set_current_action('網路連線狀態不穩定：等待5秒後點「重新嘗試」',
            run_started_at=self.state.life_started_at)
        while self._retry_allowed():
            due=time.monotonic()+WAIT_S
            while self._retry_allowed() and time.monotonic()<due:
                time.sleep(min(.05,max(0.,due-time.monotonic())))
            if not self._retry_allowed():
                return
            try:
                frame=_capture(self.cfg,self.win)
                dialogs=detect_game_stop(frame)
            except (OSError,ValueError,RuntimeError):
                continue
            if not self._retry_allowed():
                return
            if dialogs:
                return frame
            try:point=_network_retry_point(frame,self.win)
            except FrameUnavailable:continue
            if point is None:
                apply_stage_verify('網路重新嘗試',True)
                set_current_action('重新嘗試彈窗已消失，重新辨識目前畫面',
                    run_started_at=self.state.life_started_at)
                return
            if frame.shape[:2] != (self.win.height,self.win.width):
                raise RuntimeError('重新嘗試前客戶區尺寸改變')
            apply_stage_verify('網路重新嘗試',True)
            self.retry_point=point
            own_production = not in_test_mode() and not in_production_mode()
            try:
                if own_production:
                    production_mode(True)
                method='sendinput' if in_test_mode() else production_click_method(self.cfg)[0]
                with foreground_input_scope(self.win.hwnd,win=self.win):
                    sent=stage_click('網路重新嘗試',
                        lambda x,y:click_client(self.win,x,y,method=method),*point)
            except RuntimeError as exc:
                if self._retry_allowed():
                    self._retry_note(frame,'network_retry_refused',str(exc))
                continue
            finally:
                if own_production:
                    production_mode(False)
                self.retry_point=None
                release_mouse_buttons()
            if self._retry_allowed() and sent:
                self._retry_note(frame,'network_retry_clicked',f'已點「重新嘗試」；客戶區座標={point}；不重發主要動作')

    def _wait_network(self,frame):
        """Keep this exact executor call suspended; never restart an action."""
        self.network_after_frame = None
        self.network_wait_started = time.monotonic()
        try:
            return self._wait_network_body(frame)
        finally:
            self.network_wait_s += max(0.0,time.monotonic()-self.network_wait_started)
            self.network_wait_started = None

    def _wait_network_body(self,frame):
        from mm_assist.perception.network_toast import network_unstable, POLL_INTERVAL_S
        from mm_assist.life_plan.controller import get_controller, set_current_action, observe_action_completion
        from mm_assist.life_plan.action_finish import StpSample
        from mm_assist.safety.input import release_mouse_buttons
        from mm_assist.safety.lease import in_test_mode, current_lease
        from mm_assist.life_plan.anomalies import log_life_anomaly

        previous = get_controller().current_action
        release_mouse_buttons()
        observe_action_completion(StpSample(None,0,0,False), now=time.monotonic(),
            item_id=self.state.current.id,run_started_at=self.state.life_started_at)
        set_current_action('等待網路恢復：每2秒檢查「網路不穩定。」',run_started_at=self.state.life_started_at)
        log_life_anomaly(plan_title=self.state.current.title,plan_id=self.state.current.id,
            kind=self.state.current.kind,tag='network_wait_started',stage='network_unstable',
            extra='保留当前执行位置；每2秒只读检查MMML窗口，不重发主要动作',run_started_at=self.state.life_started_at)
        due = time.monotonic()+POLL_INTERVAL_S
        while self.active():
            lease = current_lease() if in_test_mode() else None
            if in_test_mode() and (lease is None or not lease.alive()):
                return None
            remaining = due-time.monotonic()
            if remaining > 0:
                time.sleep(min(.05,remaining))
                continue
            due = time.monotonic()+POLL_INTERVAL_S
            frame = _capture(self.cfg,self.win)
            if not self.active():
                return None
            try:
                dialogs = detect_game_stop(frame)
                if dialogs:return frame
                if network_unstable(frame,win=self.win):continue
            except FrameUnavailable:
                continue
            if not self.active():
                return None
            set_current_action(previous,run_started_at=self.state.life_started_at)
            log_life_anomaly(plan_title=self.state.current.title,plan_id=self.state.current.id,
                kind=self.state.current.kind,tag='network_wait_finished',stage='network_clear',
                extra='当前MMML窗口确认提示消失；继续当前执行位置',run_started_at=self.state.life_started_at)
            self.checked = time.monotonic()
            self.network_after_frame = frame.copy() if isinstance(frame,np.ndarray) else frame
            self.network_cleared_at = time.time()
            return frame
        return None

    def check(self,*,force=False,allow_frame_wait=False,allow_native_wait=False,check_network=True):
        if self.stopped:
            return True
        if not self.active():
            return True
        if not int(getattr(self.win,'hwnd',0) or 0):
            return False
        now = time.monotonic()
        if not force and now-self.checked < .2:
            return False
        self.checked = now
        frame = None
        try:
            frame = _capture(self.cfg,self.win)
            native_wait = allow_native_wait and not allow_frame_wait
            native_busy_seen = False
            deadline = time.monotonic() + (NATIVE_READ_WAIT_S if native_wait else FRAME_WAIT_S)
            samples = NATIVE_READ_WAIT_SAMPLES if native_wait else FRAME_WAIT_SAMPLES
            for attempt in range(samples):
                if not self.active():
                    return True
                try:
                    dialogs = detect_game_stop(frame)
                    if check_network and not dialogs and self.retry_point is None:
                        from mm_assist.perception.network_toast import network_unstable
                        if network_unstable(frame,win=self.win):
                            frame = self._wait_network(frame)
                            if frame is None:
                                return True
                            dialogs = detect_game_stop(frame)
                    if not dialogs:
                        retry = _network_retry_point(frame,self.win)
                        if self.retry_point is not None:
                            if check_network and retry != self.retry_point:
                                raise RuntimeError('click_ui_not_ready: 重新嘗試畫面或落點已改變')
                        elif retry is not None:
                            fatal_frame = self._retry_network(frame) if check_network else None
                            if fatal_frame is None:
                                self.stopped = True
                                return True
                            frame = fatal_frame
                            dialogs = detect_game_stop(frame)
                    if native_busy_seen and not dialogs:
                        logging.getLogger(__name__).info('native_read_recovered attempt=%s native_wait=%s network=%s plan=%s run=%s',
                            attempt+1, allow_native_wait, check_network, self.state.current.id, self.state.life_started_at)
                    break
                except FrameUnavailable as exc:
                    if isinstance(exc, NativeReadBusy):
                        native_busy_seen = True
                        logging.getLogger(__name__).info('native_read_busy attempt=%s force=%s frame_wait=%s native_wait=%s network=%s plan=%s run=%s',
                            attempt+1, force, allow_frame_wait, allow_native_wait, check_network,
                            self.state.current.id, self.state.life_started_at)
                    if not allow_frame_wait and not (allow_native_wait and isinstance(exc, NativeReadBusy)):
                        raise
                    if attempt == 0:
                        from mm_assist.life_plan.controller import observe_action_completion
                        from mm_assist.life_plan.action_finish import StpSample
                        observe_action_completion(StpSample(None,0,0,False),
                            now=time.monotonic(),item_id=self.state.current.id,
                            run_started_at=self.state.life_started_at)
                    remaining = deadline-time.monotonic()
                    if attempt+1 >= samples or remaining <= 0:
                        raise
                    time.sleep(min(.02 if native_wait else .1,remaining))
                    if not self.active():
                        return True
                    if time.monotonic() >= deadline:
                        raise
                    frame = _capture(self.cfg,self.win)
            reason = '；'.join(LABELS[d] for d in dialogs)
        except Exception as exc:
            self.observation_failure = exc
            self.observation_error = {'type': type(exc).__name__, 'detail': str(exc)}
            logging.getLogger(__name__).warning('game_stop_observation_failed type=%s detail=%s plan=%s run=%s',
                type(exc).__name__, str(exc), self.state.current.id, self.state.life_started_at)
            if self.retry_point is not None:
                if isinstance(exc,NativeSessionChanged):raise
                raise RuntimeError('click_ui_not_ready: 重新嘗試前未能核驗目前畫面') from exc
            dialogs = ()
            reason = ('状态栏配置已更新，请重启状态栏' if isinstance(exc,NativeSessionChanged)
                      else f'未能核验游戏阻挡弹窗（{type(exc).__name__}）')
            if isinstance(exc, NativeReadBusy):
                reason += f'；{exc}'
            if isinstance(exc, FrameUnavailable) and not self.state.pause_on_failure:
                if not self.active():
                    return True
                self.stopped = True
                global _FRAME_FAILURE
                from mm_assist.life_plan.controller import get_controller, observe_action_completion, set_current_action
                already_saved = (_FRAME_FAILURE is not None
                    and _FRAME_FAILURE[:2] == (self.state.life_started_at,self.state.current.id))
                key = (self.state.life_started_at, self.state.current.id)
                fishing = self.state.current.kind == 'fishing'
                retryable = (isinstance(exc, NativeReadBusy) and (fishing or key not in _INPUT_SENT_KEYS
                    and get_controller().pending_action is None))
                if already_saved:
                    retryable &= len(_FRAME_FAILURE) > 3 and _FRAME_FAILURE[3]
                _FRAME_FAILURE = (*key, reason, retryable) if isinstance(exc, NativeReadBusy) else (*key, reason)
                from mm_assist.life_plan.action_finish import StpSample
                from mm_assist.safety.input import release_mouse_buttons
                observe_action_completion(StpSample(None,0,0,False),
                    now=time.monotonic(),item_id=self.state.current.id,
                    run_started_at=self.state.life_started_at)
                release_mouse_buttons()
                set_current_action('等待原生读数恢复，暂不输入' if isinstance(exc, NativeReadBusy)
                                   else '等待有效游戏画面，暂不输入；恢复画面后处理失败项',
                                   run_started_at=self.state.life_started_at)
                if not already_saved:
                    self._evidence(frame,dialogs,reason,self.state)
                return True
        if not self.active():
            return True
        if not reason:
            return False
        self.stopped = True
        from mm_assist.life_plan.controller import pause_life
        paused = pause_life(run_started_at=self.state.life_started_at,
                            item_id=self.state.current.id,reason=reason)
        if (not paused.paused or paused.life_started_at != self.state.life_started_at
                or paused.current != self.state.current):
            return True
        self._evidence(frame,dialogs,reason,paused)
        return True

    def _evidence(self,frame,dialogs,reason,paused):
        from mm_assist.life_plan import anomalies
        from mm_assist.perception.state_ui import read_state_ui
        from mm_assist.platform.capture import save_capture
        shot = ''
        try:
            if frame is not None:
                if not isinstance(frame,np.ndarray):frame=_capture_evidence(self.cfg,self.win)
                shot = str(save_capture(frame,anomalies.ROOT/anomalies.SHOT_REL,prefix='game_stop'))
                view = read_state_ui()
                record = {'ts':time.time(),'dialogs':dialogs,'reason':reason,
                    'run_started_at':paused.life_started_at,'plan_id':paused.current.id,
                    'hwnd':getattr(self.win,'hwnd',0),'ui':view.raw if view else None,
                    'action_issued':paused.pending_action is not None or bool(paused.gather_pending_id),
                    'pending_action':repr(paused.pending_action),'input_events':0,
                    'native_stop':getattr(self,'stop_view',None)}
                record['observation_error'] = getattr(self,'observation_error',None)
                from pathlib import Path
                Path(shot).with_suffix('.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n','utf-8')
        except Exception:
            pass
        anomalies.log_life_anomaly(plan_title=paused.current.title,plan_id=paused.current.id,
            kind=paused.current.kind,tag='game_stop_paused' if paused.paused else 'game_frame_wait',
            stage=','.join(dialogs) or 'unverified',
            extra=f'{reason}；原图={shot}；' + ('不确认、不脱困、不跳过、不自动恢复'
                if paused.paused else '未识别为弹窗；有效新图前不输入、不推进队列'),
            run_started_at=paused.life_started_at)


def network_wait_seconds() -> float:
    """Only business wait budgets exclude this scope's network hold."""
    watch = _WATCH.get()
    if watch is None:
        return 0.0
    active = (max(0.0,time.monotonic()-watch.network_wait_started)
              if watch.network_wait_started is not None else 0.0)
    return watch.network_wait_s+active


def operation_monotonic() -> float:
    return time.monotonic()-network_wait_seconds()


def operation_wall_time() -> float:
    return time.time()-network_wait_seconds()


def network_input_unchanged(point) -> bool:
    watch = _WATCH.get()
    if watch is None:
        return False
    if watch.retry_point is not None:
        return watch.active() and tuple(point or ()) == watch.retry_point
    target = _NATIVE_TARGET.get()
    if target is not None:
        if (target[0] is not watch or tuple(point or ()) != target[1] or not watch.active()
                or target[3] != tuple(reversed(getattr(watch.network_after_frame,'shape',())[:2]))):
            return False
        target[4] = target[2]()
        return target[4] is not None
    located = _LOCATED_RESULT.get()
    if located is not None:
        return _located_result_current(point)
    return False


@contextmanager
def native_target_input(point, current, client_size):
    watch = _WATCH.get()
    target = [watch,tuple(point),current,client_size,None] if watch is not None and current is not None else None
    token = _NATIVE_TARGET.set(target)
    try:
        yield
    finally:
        _NATIVE_TARGET.reset(token)


def network_native_target_stack_current(stack,point,win):
    target = _NATIVE_TARGET.get()
    if target is None or network_wait_seconds() <= 0:
        return True
    from mm_assist.memory.process import pid_from_hwnd
    where = target[4]
    return bool(where is not None and target[0] is _WATCH.get() and target[0].active()
        and tuple(point or ()) == target[1] and win.hwnd == target[0].win.hwnd
        and (win.width,win.height) == target[3] and stack.ready and not stack.error
        and tuple(stack.names) == tuple(where.stack_names)
        and stack.process_identity == where.mmml_view.get('process_identity')
        and stack.process_identity.get('pid') == pid_from_hwnd(win.hwnd)
        and where.stack_sampled_ts <= stack.sampled_ts <= time.time()+.05
        and time.time()-stack.sampled_ts <= 1.5)


def network_retry_input_stack_current(names, point, hwnd, sampled_ts):
    watch = _WATCH.get()
    if (watch is None or watch.retry_point is None or not watch.active()
            or tuple(point or ()) != watch.retry_point or int(hwnd or 0) != int(watch.win.hwnd)
            or not 0 <= time.monotonic() - watch.checked <= 2.0
            or not 0 <= time.time() - sampled_ts <= 2.0):
        return False
    from mm_assist.memory.readers.ui_stack import input_blocking_layers
    ordered = list(names or ())
    instances = [name for name in ordered if name.endswith('Instance')]
    return (ordered.count('ButtonCommonPopupUIState') == 1
            and ordered.count('ButtonCommonPopupInstance') == 1
            and ordered.index('ButtonCommonPopupUIState') < ordered.index('ButtonCommonPopupInstance')
            and instances[-1:] == ['ButtonCommonPopupInstance']
            and set(input_blocking_layers(ordered)) <= {'ClickShieldUIState', 'ClickShieldInstance'})


def _located_result_current(point):
    located = _LOCATED_RESULT.get()
    watch = _WATCH.get()
    return bool(located is not None and located[0] is watch
        and tuple(point or ()) == located[1] and network_wait_seconds() == located[2]
        and 0 <= time.time()-located[3] <= 2.5 and watch.active())


@contextmanager
def located_result_input(frame,point,*,captured_at,network_revision):
    """Bind only a newly located result-confirm point to this network generation.

    This is not an input permit: the native boundary must still force-read the
    current result stack, lease, foreground, geometry and cancellation gates.
    """
    watch = _WATCH.get()
    located = None
    if (watch is not None and network_revision > 0
            and network_revision == network_wait_seconds()
            and watch.network_cleared_at is not None
            and captured_at >= watch.network_cleared_at
            and 0 <= time.time()-captured_at <= 2.5
            and watch.network_after_frame is not None
            and getattr(frame,'shape',())[:2] == watch.network_after_frame.shape[:2]):
        located = (watch,tuple(point),network_revision,captured_at)
    token = _LOCATED_RESULT.set(located)
    try:
        yield
    finally:
        _LOCATED_RESULT.reset(token)


def network_located_result_stack_current(names,point,hwnd):
    located = _LOCATED_RESULT.get()
    if located is None:
        return True
    watch = _WATCH.get()
    return (_located_result_current(point) and int(hwnd or 0) == int(watch.win.hwnd)
        and {'FacilityResultUIInstance','FacilityResultUIState'} <= set(names))


def game_stop_scope_cancelled():
    """Fast cancellation recheck after this input's fresh frame/stack guard."""
    watch = _WATCH.get()
    return watch is not None and (watch.stopped or not watch.active())


def game_stop_interrupted(*,force=False,allow_frame_wait=False,allow_native_wait=False,check_network=True):
    watch = _WATCH.get()
    return watch is not None and watch.check(force=force,allow_frame_wait=allow_frame_wait,allow_native_wait=allow_native_wait,
                                              check_network=check_network)


def guard_life_pump(function):
    @wraps(function)
    def guarded(cfg,win,**kwargs):
        global _FRAME_FAILURE
        from mm_assist.life_plan.controller import get_controller
        state = get_controller()
        if not state.running or state.paused or state.current is None:
            return
        watch = GameStopWatch(cfg,win,state)
        token = _WATCH.set(watch)
        try:
            if not watch.check(force=True,allow_frame_wait=True):
                failure = _FRAME_FAILURE
                if failure is not None:
                    _FRAME_FAILURE = None
                    if failure[:2] == (state.life_started_at,state.current.id):
                        pending = get_controller().pending_action
                        retry_unissued = (len(failure) > 3 and failure[3] and (state.current.kind == 'fishing'
                            or pending is None and failure[:2] not in _INPUT_SENT_KEYS))
                        if (pending is None or not pending.actions_complete) and not retry_unissued:
                            from mm_assist.life_plan.bar_ui import _note_fail_and_continue
                            _note_fail_and_continue(win=win,item=state.current,
                                reason='game_frame_unavailable',extra=failure[2],
                                run_started_at=state.life_started_at)
                            return
                result = function(cfg,win,**kwargs)
                return result
        finally:
            _WATCH.reset(token)
    return guarded
