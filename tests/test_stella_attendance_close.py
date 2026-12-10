from contextlib import nullcontext
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import attendance, ui_logic, ui_nav
from mm_assist.life_plan import controller
from mm_assist.safety import input as inputs, lease


@pytest.mark.parametrize('change', ['none', 'paused', 'new_run', 'new_item', 'during_click'])
def test_stella_x_uses_native_navigation_and_preserves_pending(monkeypatch, change):
    item = object()
    pending = object()
    state = NS(running=True, paused=False, current=item, life_started_at=1000, pending_action=pending)
    current = NS(**vars(state))
    if change == 'paused':
        current.paused = True
    if change == 'new_run':
        current.life_started_at += 1
    if change == 'new_item':
        current.current = object()
    monkeypatch.setattr(controller, 'get_controller', lambda: current)
    monkeypatch.setattr(controller, 'set_current_action', lambda *a, **k: None)
    monkeypatch.setattr(ui_logic, 'resolve_navigation', lambda *a, **k:
                        NS(mmml_view={'owner_kind': 'stella_recommend'}))
    monkeypatch.setattr(inputs, 'foreground_input_scope', lambda *a, **k: nullcontext())
    monkeypatch.setattr(inputs, 'click_client', lambda *a, **k: clicks.append((a,k)) or True)
    monkeypatch.setattr(attendance, '_preserve_daily_input', lambda *a:
                        pytest.fail('closing Stella must not reserve another attendance reward'))
    calls, clicks = [], []
    def navigate(target, **kwargs):
        assert target.page == 'main_hud' and kwargs['native_only']
        assert lease.in_production_mode()
        calls.append(target.page)
        if change == 'during_click':
            current.paused = True
        sent = kwargs['click'](1862, 58)
        return NS(ok=bool(sent))
    monkeypatch.setattr(ui_nav, 'ensure_node', navigate)
    lease.production_mode(False)
    try:
        assert attendance.handle_attendance(NS(hwnd=7,width=1920,height=1440), state)
        assert calls == (['main_hud'] if change in ('none','during_click') else [])
        assert len(clicks) == int(change == 'none')
        assert state.pending_action is pending and state.current is item
        assert not lease.in_production_mode()
    finally:
        lease.production_mode(False)


@pytest.mark.parametrize('owner', ['', 'quick_navigator', 'currency_wallet'])
def test_other_overlays_do_not_dispatch_stella_close(monkeypatch, owner):
    monkeypatch.setattr(ui_logic, 'resolve_navigation', lambda *a, **k:
                        NS(mmml_view={'owner_kind': owner}))
    monkeypatch.setattr(ui_nav, 'ensure_node', lambda *a, **k: pytest.fail('unrelated overlay'))
    assert not attendance._handle_stella_recommendation(NS(width=1920,height=1440), object())
