import copy
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import controller
from mm_assist.life_plan.types import ExecuteResult
from mm_assist.perception import network_retry, network_toast
from mm_assist.perception.network_toast import network_unstable as observe_toast
from test_network_retry import scene, run


@pytest.mark.parametrize('consumer', ['retry', 'toast', 'stop'])
@pytest.mark.parametrize('error,expected', [
    ('client_session_changed', 'NativeSessionChanged'),
    ('reader_busy', 'NativeReadBusy'),
    ('heap_read_busy', 'NativeReadBusy'),
    ('unknown', 'FrameUnavailable'),
])
def test_native_errors_keep_permanent_and_transient_failures_distinct(monkeypatch, consumer, error, expected):
    def read(*args, diagnostics, **kwargs):
        diagnostics['error'] = error
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',
                        lambda: NS(read_network_ui=read, read_mmml_windows=read, read_stop_ui=read))
    with pytest.raises(Exception) as caught:
        if consumer == 'retry':
            network_retry.observe_network_retry(None, NS(width=960, height=720))
        else:
            network_toast.read_alert_windows(stop=consumer == 'stop')
    assert type(caught.value).__name__ == expected


@pytest.mark.parametrize('tracking', [False, True])
@pytest.mark.parametrize('phase,kind,failed_reader,at', [
    ('initial', 'feed', 'stop', 0.),
    ('retry_stop', 'gather', 'stop', 5.),
    ('retry_button', 'feed', 'retry', 5.),
    ('input_boundary', 'claim', 'retry', 5.),
    ('toast_wait', 'repair', 'toast', 2.),
])
def test_session_change_pauses_same_plan_without_replaying_pending_action(
        scene, monkeypatch, tracking, phase, kind, failed_reader, at):
    m = scene.m
    item = replace(scene.item, kind=kind)
    controller._STATE.current = item
    controller._STATE.queue = [item]
    controller._STATE.pause_on_failure = tracking
    controller.wait_action_completion(item.id, 1000, ExecuteResult(False, 'action_pending', action_issued=True))
    if kind == 'gather':
        controller._STATE.gather_pending_id = item.id
        controller._STATE.gather_pending_run = 1000
    before = controller.get_controller()
    observations, boundaries, evidence = [], [], []

    def read(name, diagnostics):
        observations.append((name, scene.clock[0]))
        if name == failed_reader and scene.clock[0] >= at and (phase != 'input_boundary' or boundaries):
            diagnostics['error'] = 'client_session_changed'
            return None
        if name == 'retry':
            return copy.deepcopy(scene.native)
        return {'profile': 'system_alerts' if name == 'stop' else 'mmml_windows',
                'game_pid': 99, 'process_identity': {'verified': True, 'pid': 99},
                'windows': [{'root_tag': network_toast.TAG, 'visible': True}]
                    if phase == 'toast_wait' and name == 'toast' else [], 'popups': []}

    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader', lambda: NS(
        read_network_ui=lambda *a, diagnostics, **k: read('retry', diagnostics),
        read_mmml_windows=lambda *, diagnostics: read('toast', diagnostics),
        read_stop_ui=lambda *, diagnostics: read('stop', diagnostics)))
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda hwnd: 99)
    monkeypatch.setattr(m, '_native_stop_fact', lambda: network_toast.read_alert_windows(scene.win, stop=True))
    monkeypatch.setattr(network_toast, 'network_unstable', observe_toast)
    monkeypatch.setattr(m.GameStopWatch, '_evidence', lambda self, frame, dialogs, reason, state:
                        evidence.append((reason, state)))
    monkeypatch.setattr(m.GameStopWatch, '_retry_note', lambda *a: None)

    def sleep(seconds):
        scene.clock[0] += seconds
        assert scene.clock[0] <= 6, 'permanent session failure must not enter another retry period'

    def click(*args, **kwargs):
        boundaries.append(scene.clock[0])
        if not m.game_stop_interrupted(force=True):
            scene.clicks.append('unexpected dispatch')
        return False

    monkeypatch.setattr(m.time, 'sleep', sleep)
    monkeypatch.setattr('mm_assist.safety.input.click_client', click)
    assert run(scene) == []
    state = controller.get_controller()
    assert state.paused and not state.running
    assert '配置已更新，请重启状态栏' in state.current_action
    assert scene.clock[0] == pytest.approx(at)
    assert scene.clicks == []
    assert boundaries == ([5.] if phase == 'input_boundary' else [])
    assert state.current == before.current and state.queue == before.queue
    assert state.pending_action == before.pending_action
    assert (state.gather_pending_id, state.gather_pending_run) == (before.gather_pending_id, before.gather_pending_run)
    assert not state.skipped_plan_keys and not state.skipped_claim_facilities
    assert len(evidence) == 1 and '配置已更新，请重启状态栏' in evidence[0][0]
    assert any(name == failed_reader and clock >= at for name, clock in observations)
