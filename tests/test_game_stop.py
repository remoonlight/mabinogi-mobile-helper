from native_geometry import synthetic_frame
import importlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.life_plan import bar_ui, controller
from mm_assist.life_plan.game_stop import ClientGeometry
from native_geometry import recorded_geometry
from synthetic_stop_facts import install_stops,stop_fact
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot, PlanItem

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / 'tests/fixtures/game_stop'


def module():
    return importlib.import_module('mm_assist.life_plan.game_stop')


def pixel_evidence(name='both_1920.png'):
    return synthetic_frame(FIX / name)


def frame_geometry(name='both_1920.png'):
    return recorded_geometry(FIX/name)




@pytest.fixture
def life(monkeypatch):
    controller.reset_controller_for_tests()
    bar_ui.reset_pump_settle()
    bar_ui.reset_recovery_for_tests()
    current = PlanItem('p1','feed','投料 布料', facility='cloth', recipe='布料')
    tail = PlanItem('p2','claim','领取金屬',facility='metal')
    monkeypatch.setattr(controller,'plan_life',lambda *a,**k:[current,tail])
    controller.start_life(snapshot=LifeSnapshot(ok=True),now=1000)
    monkeypatch.setattr(bar_ui,'_execution_page_ready',lambda _:True)
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',
                        lambda: SimpleNamespace(fresh=True, stp=0))
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once',
                        lambda *a,**k:pytest.fail('dialog must never trigger recovery'))
    monkeypatch.setattr(module(),'_capture',lambda *a:frame_geometry())
    monkeypatch.setattr(module(),'_capture_evidence',lambda *a:pixel_evidence())
    install_stops(monkeypatch,module())
    yield current,tail
    controller.reset_controller_for_tests()


@pytest.mark.parametrize('kind',['feed','claim','gather','repair'])
@pytest.mark.parametrize('tracking',[False,True])
def test_pump_stops_preserving_current_and_tail(life,monkeypatch,kind,tracking):
    from dataclasses import replace
    current,tail = life
    current = replace(current,kind=kind)
    controller._STATE.current = current
    controller._STATE.queue[0] = current
    controller._STATE.pause_on_failure = tracking
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',
                        lambda *a,**k:pytest.fail('no Life action beneath dialog'))
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    state = controller.get_controller()
    assert state.paused and not state.running
    assert state.current == current and state.queue == [current,tail]
    assert '遊戲已執行過久' in state.current_action
    assert '連線已中斷' in state.current_action


def test_pending_action_is_preserved_not_acknowledged(life):
    current,tail = life
    controller.wait_action_completion(current.id,1000,ExecuteResult(True,'done',action_issued=True),actions_complete=True)
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    state = controller.get_controller()
    assert state.paused and state.pending_action is not None
    assert state.pending_action.actions_complete and state.queue == [current,tail]


def test_popup_appearing_in_executor_aborts_before_input(life,monkeypatch):
    m = module()
    frames = iter([ClientGeometry((720,960)),frame_geometry()])
    samples=[];entered=[]
    def capture(*a):
        samples.append(True)
        return next(frames)
    monkeypatch.setattr(m,'_capture',capture)
    monkeypatch.setattr(m,'_native_stop_fact',lambda:stop_fact() if len(samples)==1 else stop_fact('runtime','disconnect'))
    clicks=[]
    def execute(*a,**k):
        from mm_assist.safety.input import _guard_before_input
        entered.append(True)
        _guard_before_input('click',SimpleNamespace(hwnd=123),method='sendinput',client_xy=(10,10))
        clicks.append((10,10))
        return ExecuteResult(True,'done')
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',execute)
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    assert clicks == [] and controller.get_controller().paused
    assert entered == [True] and len(samples) == 2


def test_late_old_capture_cannot_pause_new_start(life,monkeypatch):
    m = module()
    def capture(*a):
        controller.start_life(snapshot=LifeSnapshot(ok=True),now=2000)
        return frame_geometry()
    monkeypatch.setattr(m,'_capture',capture)
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    state=controller.get_controller()
    assert state.life_started_at==2000 and state.running and not state.paused


def test_user_pause_during_capture_is_not_overwritten(life,monkeypatch):
    def capture(*a):
        controller.pause_life()
        return frame_geometry()
    monkeypatch.setattr(module(),'_capture',capture)
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    state=controller.get_controller()
    assert state.paused and state.current_action == '已暂停：投料 布料'


def test_bad_capture_stops_without_calling_it_no_dialog(life,monkeypatch):
    controller._STATE.pause_on_failure = True
    monkeypatch.setattr(module(),'_capture',lambda *a:None)
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    assert controller.get_controller().paused
    assert '未能核验' in controller.get_controller().current_action


def test_removed_dialog_does_not_auto_resume(life,monkeypatch):
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    monkeypatch.setattr(module(),'_capture',lambda *a:ClientGeometry((720,960)))
    monkeypatch.setattr(module(),'_native_stop_fact',lambda:stop_fact())
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=123))
    assert controller.get_controller().paused
