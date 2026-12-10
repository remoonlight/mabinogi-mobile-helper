from types import SimpleNamespace
from native_geometry import recorded_geometry
import pytest
from mm_assist.config import ROOT
from mm_assist.life_execute import ui_nav, ui_logic
from mm_assist.life_plan import bar_ui, controller
from mm_assist.life_plan.types import LifeSnapshot, PlanItem, ExecuteResult


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    controller.reset_controller_for_tests()
    monkeypatch.setattr('mm_assist.life_plan.anomalies.log_life_anomaly', lambda **k: None)
    monkeypatch.setattr('mm_assist.life_plan.anomalies.cache_fail_shot', lambda *a, **k: '')
    yield
    controller.reset_controller_for_tests()
    bar_ui.reset_pump_settle()


def test_loading_does_not_dispatch_or_skip_next_plan_then_ready_hud_dispatches(monkeypatch):
    item = PlanItem('p1', 'feed', '投料', facility='cloth', recipe='布料')
    monkeypatch.setattr(controller, 'plan_life', lambda *a, **k: [item])
    controller.start_life(snapshot=LifeSnapshot(ok=True), now=1000)
    loading = recorded_geometry(ROOT/'tests/fixtures/process_stance/gather_loading.png')
    hud = recorded_geometry(ROOT/'tests/fixtures/process_stance/map_open_stale_point.png')
    assert loading is not None and hud is not None
    images = [loading, hud]
    from synthetic_hud_facts import install_hud
    install_hud(monkeypatch,lambda:images[0] is hud)
    calls = []
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',
                        lambda item, **k: calls.append(item) or ExecuteResult(True,'done'))
    win = SimpleNamespace(hwnd=7,width=hud.shape[1],height=hud.shape[0])
    bar_ui.pump_life_once(None,win)
    assert calls == [] and controller.get_controller().current == item
    assert controller.get_controller().running
    images.pop(0)
    bar_ui.pump_life_once(None,win)
    assert calls == [item]


def test_known_facility_is_not_forced_to_hud_before_repair(monkeypatch):
    item = PlanItem('p1','repair','修理')
    monkeypatch.setattr(controller, 'plan_life', lambda *a, **k: [item])
    controller.start_life(snapshot=LifeSnapshot(ok=True), now=1000)
    monkeypatch.setattr(ui_logic, 'resolve_navigation', lambda _, **kwargs: ui_logic.UiWhere('facility:cloth',0,0,0,'fixture'))
    monkeypatch.setattr(ui_nav, '_hud_xy', lambda *a, **k: pytest.fail('known facility is prepared by executor'))
    calls = []
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',
                        lambda item, **k: calls.append(item) or ExecuteResult(True,'done'))
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=7,width=1920,height=1440))
    assert calls == [item]


def test_page_wait_is_bounded_and_skips_unissued_item_without_input(monkeypatch):
    first = PlanItem('p1','gather','采集',recipe='淨淨蘑菇')
    next_item = PlanItem('p2','repair','修理')
    monkeypatch.setattr(controller, 'plan_life', lambda *a, **k: [first,next_item])
    controller.start_life(snapshot=LifeSnapshot(ok=True), now=1000)
    monkeypatch.setattr(bar_ui,'_execution_page_ready',lambda _:False)
    recoveries = []
    monkeypatch.setattr('mm_assist.life_execute.ui_recover.recover_once',
        lambda *a, **k: recoveries.append(1) or {'ok': False})
    clock = [0.0]
    monkeypatch.setattr(bar_ui.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute', lambda *a,**k:pytest.fail('loading accepts no input'))
    for ts in (0.0,59.0):
        clock[0] = ts
        bar_ui.pump_life_once(None,SimpleNamespace(hwnd=7,width=1920,height=1440))
        assert controller.get_controller().current == first
    clock[0] = 60.0
    bar_ui.pump_life_once(None,SimpleNamespace(hwnd=7,width=1920,height=1440))
    assert controller.get_controller().current == next_item
    assert recoveries == [1, 1]


@pytest.mark.parametrize(('entry_menu', 'allow_dialog'), [(False, False), (True, False), (False, True)])
def test_recognized_npc_goodbye_reaches_real_prepare_and_closes_before_dispatch(monkeypatch, entry_menu, allow_dialog):
    from mm_assist.life_execute import ui_act
    from test_native_npc_dispatch import install_scene
    state=install_scene(monkeypatch,entry_menu=entry_menu)
    item=PlanItem('p1','gather','采集',recipe='淨淨蘑菇')
    monkeypatch.setattr(controller,'plan_life',lambda *a,**k:[item])
    controller.start_life(snapshot=LifeSnapshot(ok=True),now=1000)
    dispatched=[]
    def execute(item,**kwargs):
        result=ui_act.prepare_to('main_hud',grab=state.grab,click=state.click,
            sleep_fn=lambda _:None,read_stp=lambda:0,allow_dialog=allow_dialog,native_only=True)
        if result.ok:
            assert state.page=='hud'
            dispatched.append(item)
        return result
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',execute)
    bar_ui.pump_life_once(None,state.win)
    assert dispatched==[item]
    assert len(state.clicks)==(2 if entry_menu else 1)
    assert state.clicks[-1]==(960,720)
    if entry_menu:assert state.clicks[0]==(1138,1337)
