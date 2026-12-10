from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import repair_dialog as repair, ui_act, attendance
from mm_assist.life_plan import bar_ui, controller
from mm_assist.safety import input as inputs, lease
from test_repair_equipped_native import equipped, WIN
from test_repair_controls_native import install_controls


@pytest.fixture
def skip(monkeypatch, equipped):
    native = install_controls('skip', equipped, monkeypatch)
    lease.production_mode(False)
    state = NS(running=True, paused=False, current=NS(id='p1', kind='gather'),
               life_started_at=1000, pending_action=object(), snapshot=None, refresh_requested=True)
    monkeypatch.setattr(controller, 'get_controller', lambda: state)
    monkeypatch.setattr(controller, 'select_ready_current', lambda: state)
    monkeypatch.setattr(controller, 'set_current_action', lambda *a, **k: None)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(inputs, 'foreground_input_scope', lambda *a, **k: nullcontext())
    monkeypatch.setattr(bar_ui, '_INPUT_YIELD', None)
    return native, state


@pytest.mark.parametrize('kind', ['gather', 'process', 'repair', 'craft'])
def test_any_active_plan_skips_before_page_refresh_or_pending_completion(skip, monkeypatch, kind):
    native, state = skip
    state.current.kind = kind
    pending = state.pending_action
    def forbidden(*a, **k):
        pytest.fail('skip must precede page, completion, attendance and execution gates')
    monkeypatch.setattr(bar_ui, '_execution_page_ready', forbidden)
    monkeypatch.setattr(bar_ui, '_finish_pending_action', forbidden)
    monkeypatch.setattr(attendance, 'handle_attendance', forbidden)
    bar_ui.pump_life_once.__wrapped__(None, WIN)
    assert native.clicks == [(1050, 620)]
    assert state.pending_action is pending and state.current.id == 'p1'
    assert not lease.in_production_mode()


def test_existing_production_scope_is_preserved(skip):
    native, state = skip
    lease.production_mode(True)
    assert repair.handle_life_dialog_skip(WIN, state)
    assert native.clicks == [(1050, 620)] and lease.in_production_mode()


def test_dispatch_error_restores_owned_production_scope(skip, monkeypatch):
    native, state = skip
    def fail(*a, **k):
        assert lease.in_production_mode()
        raise RuntimeError('dispatch_failed')
    monkeypatch.setattr(repair, 'click_client', fail)
    with pytest.raises(RuntimeError, match='dispatch_failed'):
        repair.handle_life_dialog_skip(WIN, state)
    assert not lease.in_production_mode() and not native.clicks


@pytest.mark.parametrize('change', ['paused', 'stopped', 'no_plan'])
def test_inactive_life_does_not_read_or_click(skip, monkeypatch, change):
    native, state = skip
    if change == 'paused':
        state.paused = True
    elif change == 'stopped':
        state.running = False
    else:
        state.current = None
    monkeypatch.setattr(repair, '_repair_control_view', lambda *a: pytest.fail('inactive'))
    assert not repair.handle_life_dialog_skip(WIN, state)
    assert not native.clicks


@pytest.mark.parametrize('fault', ['missing', 'disabled', 'covered', 'changed', 'cancel'])
def test_invalid_current_skip_never_clicks_or_completes_plan(skip, fault):
    native, state = skip
    native.fault = fault
    if fault == 'missing':
        native.data = None
    if fault == 'disabled':
        native.data['buttons']['跳過對話']['usable'] = False
    pending = state.pending_action
    repair.handle_life_dialog_skip(WIN, state)
    assert not native.clicks and state.pending_action is pending
    assert not lease.in_production_mode()


@pytest.mark.parametrize('change', ['paused', 'new_run', 'new_plan'])
def test_state_changed_during_native_recheck_prevents_dispatch(skip, monkeypatch, change):
    native, state = skip
    current = NS(**vars(state))
    original = repair._repair_control_view
    calls = []
    monkeypatch.setattr(controller, 'get_controller', lambda: current)
    def read(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append(result)
        if len(calls) == 2:
            if change == 'paused':
                current.paused = True
            elif change == 'new_run':
                current.life_started_at += 1
            else:
                current.current = object()
        return result
    monkeypatch.setattr(repair, '_repair_control_view', read)
    assert repair.handle_life_dialog_skip(WIN, state)
    assert len(calls) == 2 and not native.clicks
    assert not lease.in_production_mode()
