from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import controller
from test_game_stop_normal_continue import running


@pytest.fixture(autouse=True)
def no_input(monkeypatch):
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda **k: None)


def setup_watch(running, monkeypatch, network):
    m, *_ = running
    frames = []
    def capture(*a):
        frame = m.ClientGeometry((720, 960))
        frames.append(frame)
        return frame
    monkeypatch.setattr(m, '_capture', capture)
    monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ())
    monkeypatch.setattr(m, '_network_retry_point', network)
    return m, m.GameStopWatch(None, NS(hwnd=123), controller.get_controller()), frames


def invoke_check(m, watch, monkeypatch, entry):
    token = m._WATCH.set(watch)
    try:
        if entry == 'pump':
            from mm_assist.life_execute.ui_act import pump_aborted
            monkeypatch.setattr('mm_assist.life_plan.gather_repair.gathering_interrupted', lambda: False)
            return pump_aborted()
        return m.game_stop_interrupted(force=True, allow_native_wait=True)
    finally:
        m._WATCH.reset(token)


@pytest.mark.parametrize('entry', ['before_input', 'pump'])
def test_nonheld_check_waits_for_fresh_native_read_without_restarting_issued_navigation(running, monkeypatch, entry):
    calls = []
    def network(*a):
        calls.append(True)
        if len(calls) == 1:
            raise m.NativeReadBusy('reader_busy')
    m, watch, frames = setup_watch(running, monkeypatch, network)
    state = controller.get_controller()
    monkeypatch.setattr(m, '_INPUT_SENT_KEYS', {(state.life_started_at, state.current.id)})
    before = (state.current, state.queue[:], state.pending_action)
    assert not invoke_check(m, watch, monkeypatch, entry)
    state = controller.get_controller()
    assert len(calls) == len(frames) == 2 and frames[0] is not frames[1]
    assert not watch.stopped and m._FRAME_FAILURE is None
    assert (state.current, state.queue, state.pending_action) == before


def test_held_gesture_busy_still_aborts_immediately(running, monkeypatch):
    def network(*a):
        raise m.NativeReadBusy('heap_read_busy')
    m, watch, frames = setup_watch(running, monkeypatch, network)
    assert watch.check(force=True, check_network=False)
    assert watch.stopped and len(frames) == 1


@pytest.mark.parametrize('entry', ['before_input', 'pump'])
def test_nonheld_check_never_waits_for_unknown_native_fact(running, monkeypatch, entry):
    def network(*a):
        raise m.FrameUnavailable('unknown')
    m, watch, frames = setup_watch(running, monkeypatch, network)
    assert invoke_check(m, watch, monkeypatch, entry)
    assert watch.stopped and len(frames) == 1


@pytest.mark.parametrize('entry', ['before_input', 'pump'])
def test_nonheld_persistent_busy_has_finite_sample_cap(running, monkeypatch, entry):
    calls = []
    def network(*a):
        calls.append(True)
        raise m.NativeReadBusy('reader_busy')
    m, watch, frames = setup_watch(running, monkeypatch, network)
    assert invoke_check(m, watch, monkeypatch, entry)
    assert watch.stopped and len(calls) == len(frames) == 3


@pytest.mark.parametrize('stop', ['pause', 'fatal'])
@pytest.mark.parametrize('entry', ['before_input', 'pump'])
def test_native_wait_rechecks_user_pause_and_actual_stop(running, monkeypatch, stop, entry):
    calls = []
    def network(*a):
        calls.append(True)
        if len(calls) == 1:
            raise m.NativeReadBusy('reader_busy')
    m, watch, frames = setup_watch(running, monkeypatch, network)
    if stop == 'pause':
        monkeypatch.setattr(m.time, 'sleep', lambda seconds: controller.pause_life())
    else:
        monkeypatch.setattr(m, 'detect_game_stop', lambda frame: ('runtime',) if len(frames) > 1 else ())
    assert invoke_check(m, watch, monkeypatch, entry)
    assert controller.get_controller().paused
    assert len(calls) == 1
    assert len(frames) == (1 if stop == 'pause' else 2)
