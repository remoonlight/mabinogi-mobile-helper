from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import repair_dialog
from mm_assist.life_plan import bar_ui, controller, anomalies
from mm_assist.life_plan.types import ExecuteResult
from test_life_recovery import setup
from test_repair_equipped_native import WIN
from test_repair_equipped_native import equipped
from test_repair_intro_native import input_scene


@pytest.mark.parametrize('stage', ['entry', 'equipped'])
def test_late_repair_intro_resumes_same_plan_and_clicks_native_shield(input_scene, monkeypatch, stage):
    _, queue = setup(monkeypatch)
    calls = []
    monkeypatch.setattr(anomalies, 'cache_fail_shot', lambda *a, **k: '')
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once',
                        lambda *a, **k: calls.append('generic_recovery') or
                        {'ok': False, 'waiting': True, 'esc_sent': False, 'status': 'page_not_ready'})
    def execute(item, **kwargs):
        calls.append(item.id)
        if calls.count(item.id) == 1:
            return ExecuteResult(False, stage, '等待全部修理按钮可用')
        advanced = repair_dialog._click_repair_control(WIN, 'repair_intro')
        return ExecuteResult(bool(advanced), 'done' if advanced else 'equipped')
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', execute)
    bar_ui.pump_life_once(NS(), WIN)
    assert calls == ['p1', 'p1']
    assert input_scene.clicks == [(960, 720)]
    assert controller.get_controller().current == queue[1]


@pytest.mark.parametrize('stage', ['entry', 'equipped', 'confirm'])
def test_late_all_repair_button_resumes_same_plan(equipped, monkeypatch, stage):
    _, queue = setup(monkeypatch)
    calls = []
    monkeypatch.setattr(anomalies, 'cache_fail_shot', lambda *a, **k: '')
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once',
                        lambda *a, **k: pytest.fail('ready all-repair page must use original executor'))
    def execute(item, **kwargs):
        calls.append(item.id)
        if len(calls) == 1:
            return ExecuteResult(False, stage, '等待全部修理按钮可用')
        clicked = repair_dialog._click_repair_control(WIN, 'repair_all')
        return ExecuteResult(bool(clicked), 'done' if clicked else 'equipped')
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', execute)
    bar_ui.pump_life_once(NS(), WIN)
    assert calls == ['p1', 'p1'] and equipped.clicks == [(1050, 620)]
    assert controller.get_controller().current == queue[1]


@pytest.mark.parametrize('boundary', ['missing', 'paused', 'issued', 'tracking', 'escape_pending'])
def test_late_intro_continuation_preserves_unknown_pause_and_input_boundaries(monkeypatch, boundary):
    state, queue = setup(monkeypatch, tracking=boundary == 'tracking')
    calls = []
    monkeypatch.setattr(anomalies, 'cache_fail_shot', lambda *a, **k: '')
    def view(win, profile='repair_all', **kwargs):
        if profile != 'repair_intro':
            return None
        calls.append('intro_read')
        return None if boundary == 'missing' else {'present': True}
    monkeypatch.setattr(repair_dialog, '_repair_control_view', view)
    def execute(item, **kwargs):
        calls.append(item.id)
        if boundary == 'paused':
            controller.pause_life()
        return ExecuteResult(False, 'equipped', action_issued=boundary == 'issued')
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', execute)
    def recover(*args, **kwargs):
        calls.append('generic_recovery')
        return {'ok': False, 'waiting': True, 'esc_sent': False, 'sent_at': kwargs['after_input_at']}
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once', recover)
    if boundary == 'escape_pending':
        monkeypatch.setattr(bar_ui, '_RECOVERY_KEY', (state.life_started_at, queue[0].id))
        monkeypatch.setattr(bar_ui, '_RECOVERY_AFTER', 100.)
    bar_ui.pump_life_once(NS(), WIN)
    assert calls.count('p1') == 1
    assert ('intro_read' in calls) is (boundary == 'missing')
    assert ('generic_recovery' in calls) is (boundary in {'missing', 'escape_pending'})


def test_verified_intro_cannot_reset_or_loop_past_existing_click_budget(input_scene, monkeypatch):
    _, queue = setup(monkeypatch)
    calls = []
    monkeypatch.setattr(anomalies, 'cache_fail_shot', lambda *a, **k: '')
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once',
                        lambda *a, **k: pytest.fail('verified intro must stay in repair executor'))
    def execute(item, **kwargs):
        calls.append(item.id)
        repair_dialog._click_repair_control(WIN, 'repair_intro')
        return ExecuteResult(False, 'equipped', '台词未推进')
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', execute)
    bar_ui.pump_life_once(NS(), WIN)
    assert calls == ['p1'] * 3
    assert input_scene.clicks == [(960, 720)]
    assert bar_ui._RECOVERY_COUNT == 2
