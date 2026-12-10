import json
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import anomalies, bar_ui, controller
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot
from test_life_recovery import setup


def install(monkeypatch, results=None, recover=None):
    state, queue = setup(monkeypatch)
    calls = []
    source = iter(results) if results is not None else None
    def execute(item, **kwargs):
        calls.append(('execute', item.id))
        return next(source) if source is not None else ExecuteResult(False, 'no_process_btn', '没有加工钮')
    def recovery(*args, **kwargs):
        calls.append(('recover', queue[0].id))
        return recover(**kwargs) if recover else {'ok': True}
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', execute)
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once', recovery)
    monkeypatch.setattr(anomalies, 'cache_fail_shot', lambda *a, **kw: '')
    return state, queue, calls


def test_three_misses_recover_once_then_three_misses_back_up_and_skip(monkeypatch):
    state, queue, calls = install(monkeypatch)
    for count in (1, 2):
        bar_ui.pump_life_once(None, None)
        assert controller.get_controller().current == queue[0]
        assert calls == [('execute', 'p1')] * count
    bar_ui.pump_life_once(None, None)
    assert calls == [('execute', 'p1')] * 3 + [('recover', 'p1'), ('execute', 'p1')]
    assert controller.get_controller().current == queue[0]
    bar_ui.pump_life_once(None, None)
    assert controller.get_controller().current == queue[0]
    bar_ui.pump_life_once(None, None)
    assert calls.count(('execute', 'p1')) == 6 and calls.count(('recover', 'p1')) == 1
    assert controller.get_controller().current == queue[1]
    backups = list((anomalies.ROOT / anomalies.SHOT_REL).glob('*.json'))
    assert len(backups) == 1
    saved = json.loads(backups[0].read_text('utf8'))
    assert saved['item']['id'] == 'p1' and saved['run_started_at'] == state.life_started_at
    assert saved['reason'] == 'recognition_exhausted' and 'no_process_btn' in saved['extra']


@pytest.mark.parametrize('success_at', [2, 4, 6])
def test_recognition_success_clears_counter_without_extra_replay(monkeypatch, success_at):
    _, queue, calls = install(monkeypatch,
        [ExecuteResult(False, 'no_process_btn')] * (success_at - 1) + [ExecuteResult(True, 'done')])
    for _ in range(success_at):
        bar_ui.pump_life_once(None, None)
        if controller.get_controller().current != queue[0]:break
    assert controller.get_controller().current == queue[1]
    assert calls.count(('execute', 'p1')) == success_at
    assert calls.count(('recover', 'p1')) == int(success_at > 3)
    assert bar_ui._RECOGNITION_KEY is None


def test_changed_failed_action_requires_its_own_three_consecutive_misses(monkeypatch):
    _, queue, calls = install(monkeypatch, [ExecuteResult(False, status) for status in
        ['no_process_btn', 'no_process_btn', 'unknown_ui', 'no_process_btn', 'no_process_btn']])
    for _ in range(5):bar_ui.pump_life_once(None, None)
    assert controller.get_controller().current == queue[0]
    assert calls == [('execute', 'p1')] * 5
    assert bar_ui._RECOGNITION_COUNT == 2


def test_recovery_observation_does_not_count_as_an_execution_miss(monkeypatch):
    count = []
    def recover(**kwargs):
        count.append(1)
        if len(count) == 1:
            kwargs['on_dispatch'](100.)
            return {'ok': False, 'waiting': True, 'esc_sent': True, 'sent_at': 100.}
        assert kwargs['after_input_at'] == 100.
        return {'ok': True, 'esc_sent': False}
    _, queue, calls = install(monkeypatch, recover=recover)
    for _ in range(3):bar_ui.pump_life_once(None, None)
    assert calls.count(('execute', 'p1')) == 3
    assert bar_ui._RECOGNITION_COUNT == 0
    bar_ui.pump_life_once(None, None)
    assert calls.count(('execute', 'p1')) == 4
    assert bar_ui._RECOGNITION_COUNT == 1 and controller.get_controller().current == queue[0]


def test_pause_resume_preserves_recognition_attempts_and_single_recovery(monkeypatch):
    _, queue, calls = install(monkeypatch)
    for _ in range(3):bar_ui.pump_life_once(None, None)
    assert calls.count(('recover', 'p1')) == 1 and bar_ui._RECOGNITION_COUNT == 1
    controller.pause_life()
    bar_ui.pump_life_once(None, None)
    assert calls.count(('execute', 'p1')) == 4
    controller.resume_life()
    bar_ui.pump_life_once(None, None)
    assert controller.get_controller().current == queue[0]
    bar_ui.pump_life_once(None, None)
    assert controller.get_controller().current == queue[1]
    assert calls.count(('execute', 'p1')) == 6 and calls.count(('recover', 'p1')) == 1


@pytest.mark.parametrize('dispatched', [False, True])
def test_unverified_recovery_times_out_with_backup_instead_of_restarting_wait(monkeypatch, dispatched):
    clock = [0.]
    monkeypatch.setattr(bar_ui.time, 'monotonic', lambda: clock[0])
    def recover(**kwargs):
        if dispatched and not kwargs['after_input_at']:kwargs['on_dispatch'](100.)
        return {'ok': False, 'waiting': True, 'status': 'page_not_ready',
                'esc_sent': dispatched and not kwargs['after_input_at'], 'sent_at': 100. if dispatched else 0.}
    _, queue, calls = install(monkeypatch, recover=recover)
    for _ in range(3):bar_ui.pump_life_once(None, None)
    assert controller.get_controller().current == queue[0]
    clock[0] = bar_ui.RECOVERY_PAGE_WAIT_S + 1
    bar_ui.pump_life_once(None, None)
    assert controller.get_controller().current == queue[1]
    assert calls.count(('execute', 'p1')) == 3
    backups = list((anomalies.ROOT / anomalies.SHOT_REL).glob('*.json'))
    assert len(backups) == 1
    assert json.loads(backups[0].read_text('utf8'))['reason'] == 'recovery_page_timeout'
    if dispatched:assert bar_ui._RECOVERY_AFTER == 100.


@pytest.mark.parametrize('boundary', ['pause', 'new_run', 'issued', 'started', 'tracking'])
def test_recognition_retry_honors_pause_run_and_dispatch_boundaries(monkeypatch, boundary):
    _, queue, calls = install(monkeypatch)
    for _ in range(2):bar_ui.pump_life_once(None, None)
    if boundary == 'pause':
        controller.pause_life()
    elif boundary == 'new_run':
        controller.start_life(snapshot=LifeSnapshot(ok=True), now=2000)
    elif boundary == 'tracking':
        controller.pause_life()
        controller.resume_life(pause_on_failure=True)
    else:
        monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', lambda *a, **kw:
            ExecuteResult(False, 'no_process_btn', action_issued=boundary=='issued', action_started=boundary=='started'))
    bar_ui.pump_life_once(None, None)
    assert not any(kind == 'recover' for kind, _ in calls)
    if boundary == 'new_run':assert bar_ui._RECOGNITION_COUNT == 1


def test_error_backup_records_original_image_page_and_position(monkeypatch, tmp_path):
    state, queue = setup(monkeypatch)
    image = tmp_path / 'original.png';image.write_bytes(b'captured-original')
    monkeypatch.setattr(anomalies, 'cache_fail_shot', lambda *a, **kw: str(image))
    raw = {'node': 'facility:metal:鐵錠', 'mem_xy': [12., 34.], 'geo': '杜巴頓'}
    monkeypatch.setattr('mm_assist.perception.state_ui.read_state_ui',
        lambda: NS(fresh=True, pid_alive=True, raw=raw))
    path = anomalies.backup_recognition_failure(None, item=queue[0], run_started_at=state.life_started_at,
        action='点鐵錠', reason='recognition_exhausted', extra='six misses')
    saved = json.loads(Path(path).read_text('utf8'))
    assert saved['observation']['raw'] == raw and saved['screenshot'] == str(image)
    assert saved['action'] == '点鐵錠' and image.read_bytes() == b'captured-original'
