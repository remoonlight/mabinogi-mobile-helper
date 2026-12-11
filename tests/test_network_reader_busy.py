from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan import controller
from mm_assist.perception import network_retry
from test_game_stop_normal_continue import running


@pytest.fixture(autouse=True)
def no_release_input(monkeypatch):
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda **k: None)


@pytest.mark.parametrize('error', ['reader_busy', 'heap_read_busy', 'changed:0x1cbeba83534/4',
                                 'budget:recheck', 'unreadable:recheck:0x123/4'])
def test_native_contention_is_not_classified_as_bad_pixels(monkeypatch, error):
    from mm_assist.life_plan.game_stop import FrameUnavailable
    def read(*a, diagnostics, **k):
        diagnostics['error'] = error
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',
                        lambda: NS(read_network_ui=read))
    with pytest.raises(FrameUnavailable) as caught:
        network_retry.observe_network_retry(np.ones((720,960,3), np.uint8), NS(width=960,height=720))
    assert type(caught.value).__name__ == 'NativeReadBusy'


@pytest.mark.parametrize('error', ['changed', 'changed:0x123/0', 'changed:unknown/4', 'changed:0x123/4 extra',
                                 'MMML hierarchy unavailable', 'process_binding_changed', 'budget', 'budget:read',
                                 'budget:recheck extra', 'unreadable:recheck:0x123/0'])
def test_non_snapshot_errors_keep_original_unavailable_class(error):
    from mm_assist.life_plan.game_stop import FrameUnavailable, native_read_error
    assert type(native_read_error('test: ',error)) is FrameUnavailable


@pytest.mark.parametrize('dispatched', [False, True])
def test_busy_without_any_dispatched_input_keeps_same_plan(running, monkeypatch, dispatched):
    m, first, tail, valid = running
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', set(), raising=False)
    from mm_assist.safety import autofarm_gates
    monkeypatch.setattr(autofarm_gates, '_stage_counts', {'existing-stage': 1})
    monkeypatch.setattr(m, '_capture', lambda *a: valid)
    monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ())
    busy = [False]
    def network(*a):
        if busy[0]:
            raise getattr(m, 'NativeReadBusy', m.FrameUnavailable)('reader_busy')
    monkeypatch.setattr(m, '_network_retry_point', network)
    calls = []
    @m.guard_life_pump
    def pump(cfg, win):
        calls.append(controller.get_controller().current)
        if len(calls) == 1:
            if dispatched:
                getattr(m, 'note_input_dispatched', lambda: None)()
            busy[0] = True
            try:
                assert m.game_stop_interrupted(force=True)
            finally:
                busy[0] = False
    win = NS(hwnd=123)
    pump(None, win)
    assert controller.get_controller().current == first
    pump(None, win)
    state = controller.get_controller()
    if dispatched:
        assert calls == [first] and state.current == tail
    else:
        assert calls == [first,first] and state.current == first and state.queue == [first,tail]
        assert not state.skipped_claim_facilities
        assert autofarm_gates._stage_counts == {'existing-stage': 1}


@pytest.mark.parametrize('recovers',[False,True])
@pytest.mark.parametrize('error',['changed:0x1cbeba83534/4','budget:recheck'])
def test_changed_snapshot_uses_bounded_readonly_recheck_without_refunding_inputs(running,monkeypatch,recovers,error):
    m,first,tail,valid=running
    key=(1000,first.id)
    monkeypatch.setattr(m,'_INPUT_SENT_KEYS',{key})
    monkeypatch.setattr(m,'_capture',lambda *a:valid)
    monkeypatch.setattr(m,'_network_retry_point',lambda *a:None)
    from mm_assist.safety import autofarm_gates
    monkeypatch.setattr(autofarm_gates,'_stage_counts',{'existing-stage':1})
    reads=[]
    def detect(frame):
        reads.append(1)
        if not recovers or len(reads)<3:
            raise m.native_read_error('network warning native read unavailable: ',error)
        return ()
    monkeypatch.setattr(m,'detect_game_stop',detect)
    watch=m.GameStopWatch(None,NS(hwnd=123),controller.get_controller())
    assert watch.check(force=True,allow_native_wait=True,check_network=False) is (not recovers)
    assert len(reads)==3 and watch.stopped is (not recovers)
    assert m._INPUT_SENT_KEYS=={key} and autofarm_gates._stage_counts=={'existing-stage':1}
    assert controller.get_controller().current==first and controller.get_controller().queue==[first,tail]


@pytest.mark.parametrize('flags,marked', [(2, True), (4, False), (1, False)])
def test_physical_mouse_down_boundary_retains_dispatch_fact(running, monkeypatch, flags, marked):
    from mm_assist.safety import input as api
    m, first, _, _ = running
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', set())
    calls = []
    monkeypatch.setattr(api.ctypes.windll.user32, 'SendInput', lambda *a: calls.append(a) or 1)
    token = m._WATCH.set(m.GameStopWatch(None, NS(hwnd=123), controller.get_controller()))
    try:
        api._send_mouse(flags)
    finally:
        m._WATCH.reset(token)
    assert len(calls) == 1
    assert ((1000, first.id) in m._INPUT_SENT_KEYS) is marked


def test_key_down_boundary_retains_dispatch_fact(running, monkeypatch):
    from mm_assist.safety import input as api
    m, first, _, _ = running
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', set())
    monkeypatch.setattr(api.time, 'sleep', lambda _: None)
    calls = []
    monkeypatch.setattr(api.ctypes.windll.user32, 'SendInput', lambda *a: calls.append(a) or 1)
    token = m._WATCH.set(m.GameStopWatch(None, NS(hwnd=123), controller.get_controller()))
    try:
        api._send_key(0x1b)
    finally:
        m._WATCH.reset(token)
    assert len(calls) == 2 and (1000, first.id) in m._INPUT_SENT_KEYS


@pytest.mark.parametrize('change', ['pause', 'fatal'])
def test_busy_recovery_cannot_bypass_pause_or_real_stop(running, monkeypatch, change):
    m, first, _, valid = running
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', set())
    monkeypatch.setattr(m, '_capture', lambda *a: valid)
    monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ())
    inside = [False]
    def network(*a):
        if inside[0]: raise m.NativeReadBusy('reader_busy')
    monkeypatch.setattr(m, '_network_retry_point', network)
    calls = []
    @m.guard_life_pump
    def pump(cfg, win):
        calls.append(True); inside[0] = True
        try: assert m.game_stop_interrupted(force=True)
        finally: inside[0] = False
    win = NS(hwnd=123)
    pump(None, win)
    if change == 'pause': controller.pause_life()
    else: monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ('runtime',))
    pump(None, win)
    assert calls == [True] and controller.get_controller().paused
    assert controller.get_controller().current == first


def test_old_dispatch_fact_does_not_poison_new_generation(running, monkeypatch):
    from mm_assist.life_plan.types import LifeSnapshot
    m, first, _, valid = running
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', set())
    old = m.GameStopWatch(None, NS(hwnd=123), controller.get_controller())
    controller.start_life(snapshot=LifeSnapshot(ok=True), now=2000)
    token = m._WATCH.set(old)
    try: m.note_input_dispatched()
    finally: m._WATCH.reset(token)
    assert (1000,first.id) in m._INPUT_SENT_KEYS and (2000,first.id) not in m._INPUT_SENT_KEYS
    monkeypatch.setattr(m, '_capture', lambda *a: valid)
    monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ())
    inside = [False]
    def network(*a):
        if inside[0]: raise m.NativeReadBusy('reader_busy')
    monkeypatch.setattr(m, '_network_retry_point', network)
    calls = []
    @m.guard_life_pump
    def pump(cfg, win):
        calls.append(True)
        if len(calls) == 1:
            inside[0] = True
            try: assert m.game_stop_interrupted(force=True)
            finally: inside[0] = False
    pump(None, NS(hwnd=123)); pump(None, NS(hwnd=123))
    assert calls == [True,True] and controller.get_controller().current == first


def test_busy_after_mouse_down_never_replays_even_before_dispatch_callback(running, monkeypatch):
    from mm_assist.safety import input as api
    from mm_assist.life_execute import ui_act
    m, first, tail, valid = running
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', set())
    monkeypatch.setattr(m, '_capture', lambda *a: valid)
    monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ())
    inside = [False]
    def network(*a):
        if inside[0]: raise m.NativeReadBusy('reader_busy')
    monkeypatch.setattr(m, '_network_retry_point', network)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: m.game_stop_interrupted(force=True))
    down = []
    monkeypatch.setattr(api.ctypes.windll.user32, 'SendInput',
        lambda count, packet, size: down.append(packet._obj.mi.dwFlags) or 1)
    def click(x,y):
        api._send_mouse(api.MOUSEEVENTF_LEFTDOWN)
        inside[0] = True
        try:
            assert m.game_stop_interrupted(force=True)
            return False
        finally:
            inside[0] = False
            api._send_mouse(api.MOUSEEVENTF_LEFTUP)
    calls, issued = [], []
    @m.guard_life_pump
    def pump(cfg, win):
        calls.append(True)
        result = ui_act.click_spot(click, (10,10), 'principal', wait_refresh=False,
                                  on_dispatch=lambda: issued.append(True))
        assert not result.ok
    pump(None, NS(hwnd=123)); pump(None, NS(hwnd=123))
    assert calls == [True] and not issued
    assert down == [api.MOUSEEVENTF_LEFTDOWN, api.MOUSEEVENTF_LEFTUP]
    assert controller.get_controller().current == tail
