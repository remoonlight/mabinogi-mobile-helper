from copy import deepcopy

import pytest

from mm_assist.life_plan import controller, fishing_runtime as runtime, game_stop
from mm_assist.memory.readers import mmml_windows, network_ui
from mm_assist.safety.input import AbortRequested
from test_fishing_runtime import fact, session
from test_network_toast_native import windows, read_windows

NATIVE_DISPATCH = runtime._dispatch


@pytest.mark.parametrize('error', [
    'unreadable 0x24e9a89a4a0 size=8', 'unreadable:recheck:0x24bf8682000/8192',
    'budget/address', 'typeinfo_unready',
])
def test_known_native_read_failures_resume_sent_fishing_state_only_after_fresh_clear(session, monkeypatch, error):
    session.tick(fact())
    before = deepcopy(controller.get_controller().fishing)
    state = controller.get_controller()
    monkeypatch.setattr(game_stop, '_INPUT_SENT_KEYS', {(state.life_started_at, state.current.id)})
    monkeypatch.setattr(game_stop, '_capture', lambda *a: game_stop.ClientGeometry((720, 960)))
    monkeypatch.setattr(game_stop.GameStopWatch, '_evidence', lambda *a: None)
    monkeypatch.setattr(game_stop, '_network_retry_point', lambda *a: None)
    monkeypatch.setattr('mm_assist.perception.network_toast.network_unstable', lambda *a, **k: False)
    unavailable = [True]
    def detect(*a):
        if unavailable[0]:raise game_stop.native_read_error('native: ', error)
        return ()
    monkeypatch.setattr(game_stop, 'detect_game_stop', detect)
    calls = []
    @game_stop.guard_life_pump
    def pump(*a):calls.append(controller.get_controller().fishing)
    pump(None, session.win)
    assert not calls and controller.get_controller().fishing == before
    unavailable[0] = False
    pump(None, session.win)
    assert calls == [before] and controller.get_controller().running
    assert session.actions == ['cast']


@pytest.mark.parametrize('stage', ['current_hit', 'before_down'])
def test_unissued_guard_abort_rolls_back_only_new_fishing_reservation(session, monkeypatch, stage):
    watch = game_stop.GameStopWatch(None, session.win, controller.get_controller())
    token = game_stop._WATCH.set(watch)
    downs = []
    triggered = [False]
    def fail():
        watch.observation_failure = game_stop.NativeReadBusy('unreadable 0x12345 size=8')
        watch.stopped = True
        triggered[0] = True
    def aborted():
        if stage == 'current_hit' and not triggered[0]:fail()
        return watch.stopped
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted', aborted)
    monkeypatch.setattr(runtime, '_dispatch', NATIVE_DISPATCH)
    def click(*a, **k):
        fail()
        raise AbortRequested('game_stop_paused')
    monkeypatch.setattr('mm_assist.safety.input.click_client', click)
    try:
        state = session.tick(fact())
        assert triggered[0] and not downs and state.running
        assert not state.fishing.pending and not state.fishing.used_prompts
        assert '点击前弹窗核验未就绪' in state.current_action
        watch.stopped = False
        monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted', lambda: False)
        def ready_click(*a, **k):
            assert k['before_down']()
            game_stop.note_input_dispatched()
            downs.append(True)
            return True
        monkeypatch.setattr('mm_assist.safety.input.click_client', ready_click)
        session.clock[0] += .2
        session.tick(fact())
        session.tick(fact())
        assert downs == [True]
    finally:game_stop._WATCH.reset(token)


@pytest.mark.parametrize('fault', ['sent', 'unknown', 'fatal', 'session'])
def test_input_checkpoint_never_marks_uncertain_or_fatal_input_unsent(session, fault):
    watch = game_stop.GameStopWatch(None, session.win, controller.get_controller())
    token = game_stop._WATCH.set(watch)
    try:
        checkpoint = game_stop.native_input_checkpoint()
        watch.stopped = True
        watch.observation_failure = (game_stop.FrameUnavailable('unknown') if fault == 'unknown' else
            game_stop.NativeSessionChanged('changed') if fault == 'session' else
            game_stop.NativeReadBusy('reader_busy') if fault == 'sent' else None)
        if fault == 'sent':game_stop.note_input_dispatched()
        assert not game_stop.unissued_native_read_error(checkpoint)
    finally:game_stop._WATCH.reset(token)


@pytest.mark.parametrize('index', [0, 1])
def test_unready_mmml_typeinfo_is_diagnostic_instead_of_none_pointer_arithmetic(windows, monkeypatch, index):
    original = mmml_windows.resolve_klass
    calls = []
    def resolve(*a):
        calls.append(a)
        return None if len(calls) == index + 1 else original(*a)
    monkeypatch.setattr(mmml_windows, 'resolve_klass', resolve)
    diagnostics = {}
    assert read_windows(windows, diagnostics) is None
    assert diagnostics['error'] == 'typeinfo_unready'


def test_unready_popup_typeinfo_does_not_enter_instance_reader(monkeypatch):
    monkeypatch.setattr(network_ui, 'resolve_klass', lambda *a: None)
    with pytest.raises(ValueError, match='^typeinfo_unready$'):
        network_ui.read_popup_messages(type('Snapshot', (), {'handle': 1, 'read': None})(), 2, 3)
