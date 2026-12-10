import time
from types import SimpleNamespace

from mm_assist.life_plan.game_stop import ClientGeometry
from synthetic_stop_facts import stop_fact
import pytest

from mm_assist.life_execute import ui_act, ui_logic
from mm_assist.life_plan import controller, game_stop
from mm_assist.life_plan.types import LifeSnapshot, PlanItem
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests


@pytest.mark.parametrize('after_busy', ['valid', 'fatal', 'pause', 'persistent'])
def test_food_travel_confirmation_waits_for_native_read_without_resending(monkeypatch, after_busy):
    controller.reset_controller_for_tests()
    reset_stage_gates_for_tests()
    first = PlanItem('p1', 'claim', '领取 食材', facility='food')
    monkeypatch.setattr(controller, 'plan_life', lambda *a, **k: [first])
    controller.start_life(snapshot=LifeSnapshot(ok=True), now=1000)
    clock = [10.0]
    monkeypatch.setattr(game_stop.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(game_stop.time, 'sleep', lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setattr(game_stop.GameStopWatch, '_evidence', lambda *a: None)
    monkeypatch.setattr(ui_act, 'read_state_ui', lambda **k: SimpleNamespace(
        fresh=True, pid_alive=True, raw={'ui_stack_ready': True,
        'ui_stack_ts': time.time() + .01, 'ui_stack_names': ['TutorialTooltipUIState']}))
    monkeypatch.setattr('mm_assist.life_plan.gather_repair.gathering_interrupted', lambda: False)
    clicks, captures = [], []
    def capture(*a):
        captures.append(clock[0])
        if clicks and len(captures)>2 and after_busy=='pause':controller.pause_life()
        return ClientGeometry((1440,1920))
    def native_stops():
        if clicks and (len(captures)==2 or after_busy=='persistent'):
            raise game_stop.NativeReadBusy('reader_busy')
        return stop_fact('runtime','disconnect') if clicks and len(captures)>2 and after_busy=='fatal' else stop_fact()
    monkeypatch.setattr(game_stop,'_native_stop_fact',native_stops)

    monkeypatch.setattr(game_stop, '_capture', capture)

    def wait_refresh(**kwargs):
        clock[0] += .3
        return not kwargs['cancelled']()

    monkeypatch.setattr(ui_logic, 'wait_ui_params_refresh', wait_refresh)
    watch = game_stop.GameStopWatch(None, SimpleNamespace(hwnd=123), controller.get_controller())
    token = game_stop._WATCH.set(watch)
    try:
        result = ui_act._click_popup_and_verify(
            lambda *xy: clicks.append(xy) or True, (1130, 1296), '確認',
            stage='前往设施确认', popup_names=frozenset({'ButtonCommonPopupInstance'}),
            miss_status='confirm_miss', miss_message='仍有前往弹窗')
        assert clicks == [(1130, 1296)]
        assert len(captures) >= 3
        assert clock[0] <= 12.31
        state = controller.get_controller()
        assert state.current == first and state.pending_action is None
        if after_busy == 'valid':
            assert result is None and not watch.stopped
            assert state.running and not state.paused
            assert game_stop._FRAME_FAILURE is None
        else:
            assert result is not None and not result.ok
            assert state.paused is (after_busy in {'fatal', 'pause'})
    finally:
        game_stop._WATCH.reset(token)
        controller.reset_controller_for_tests()
        reset_stage_gates_for_tests()
