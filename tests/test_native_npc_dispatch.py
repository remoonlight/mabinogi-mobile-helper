import copy
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.life_execute import repair_dialog, ui_act
from mm_assist.life_plan import bar_ui, controller
from mm_assist.life_plan.types import LifeSnapshot, PlanItem
from mm_assist.memory.readers import ui_stack
from mm_assist.platform.window import WindowInfo
from mm_assist.safety import autofarm_gates as gates
from synthetic_goodbye import install_goodbye
from synthetic_hud_facts import install_hud
from synthetic_npc_keywords import add_end_keyword


def install_scene(monkeypatch, *, entry_menu=False):
    state=NS(page='menu' if entry_menu else 'goodbye',fault='',clicks=[],cancelled=False)
    identity={'pid':77,'birth':'declared-npc-dispatch'}
    native=add_end_keyword({'profile':'npc_keywords','present':True,'game_pid':77,
        'process_identity':identity,'screen_size':[1920,1440],
        'identity':[0x10000,0x20000,0x30000,0x40000,0x50000,1,0x60000],
        'models':[],'buttons':{}})
    class Reader:
        _h=0
        def read(self,**kwargs):
            return ui_stack.UiStackSnap(names=['DialogueInteractionUIState'] if state.page!='hud' else ['HudUIStepState'],
                ready=state.fault!='unready',error='unavailable' if state.fault=='error' else '',
                sampled_ts=time.time()- (10 if state.fault=='stale' else 0),process_identity=identity)
        def read_dialogue_ui(self):return copy.deepcopy(native) if state.page=='menu' else None
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',Reader)
    install_hud(monkeypatch,lambda:state.page=='hud',base=True)
    install_goodbye(monkeypatch,lambda:state.page=='goodbye')
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd',lambda _:77)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:state.cancelled)
    gates.reset_stage_gates_for_tests()
    frames={name:np.full((1440,1920,3),value,np.uint8) for name,value in [('menu',40),('goodbye',80),('hud',120)]}
    state.grab=lambda:frames[state.page]
    def click(x,y):
        state.clicks.append((x,y))
        if state.fault=='refused':return False
        state.page='goodbye' if state.page=='menu' else 'hud'
        return True
    state.click=click;state.native=native;state.win=WindowInfo(123,'declared NPC chain',0,0,1920,1440)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda _:state.grab())
    monkeypatch.setattr('mm_assist.life_plan.game_stop.sample_client',lambda _:ClientGeometry((1440,1920)))
    return state


@pytest.fixture
def scene(monkeypatch):
    controller.reset_controller_for_tests()
    yield
    controller.reset_controller_for_tests()
    gates.reset_stage_gates_for_tests()
    bar_ui.reset_pump_settle()


@pytest.mark.parametrize('native_only',[False,True])
@pytest.mark.parametrize('entry_menu',[False,True])
@pytest.mark.parametrize('allow_dialog',[False,True])
def test_both_prepare_paths_share_native_npc_exit(scene,monkeypatch,native_only,entry_menu,allow_dialog):
    state=install_scene(monkeypatch,entry_menu=entry_menu)
    result=ui_act.prepare_to('main_hud',grab=state.grab,click=state.click,native_only=native_only,
        allow_dialog=allow_dialog,read_stp=lambda:0,sleep_fn=lambda _:None)
    assert result.ok,result
    if allow_dialog and entry_menu:
        assert state.page=='menu' and state.clicks==[] and result.status=='at_node'
    else:
        assert state.page=='hud' and len(state.clicks)==(2 if entry_menu else 1)
        assert state.clicks[-1]==(960,720)
        if entry_menu:assert state.clicks[0]==(1138,1337)


@pytest.mark.parametrize('entry_menu',[False,True])
def test_native_gather_preflight_accepts_owned_npc_before_prepare(scene,monkeypatch,entry_menu):
    state=install_scene(monkeypatch,entry_menu=entry_menu)
    item=PlanItem('p1','gather','采集',recipe='淨淨蘑菇')
    monkeypatch.setattr(controller,'plan_life',lambda *a,**k:[item])
    controller.start_life(snapshot=LifeSnapshot(ok=True),now=1000)
    assert bar_ui._execution_page_ready(state.win)
    assert not state.clicks and state.page==('menu' if entry_menu else 'goodbye')


@pytest.mark.parametrize('fault',['unready','error','stale','identity','window','button','missing'])
def test_unverified_npc_menu_cannot_pass_native_dispatch_gate(scene,monkeypatch,fault):
    state=install_scene(monkeypatch,entry_menu=True);state.fault=fault
    if fault=='identity':state.native['identity'][0]=0
    elif fault=='window':state.native['game_pid']=88
    elif fault=='button':state.native['buttons']['結束對話']['usable']=False
    elif fault=='missing':state.native['present']=False
    monkeypatch.setattr(controller,'plan_life',lambda *a,**k:[PlanItem('p1','gather','采集')])
    controller.start_life(snapshot=LifeSnapshot(ok=True),now=1000)
    assert not bar_ui._execution_page_ready(state.win)
    assert not state.clicks


@pytest.mark.parametrize('fault',['cancelled','refused'])
def test_native_prepare_keeps_cancellation_and_input_result(scene,monkeypatch,fault):
    state=install_scene(monkeypatch,entry_menu=True);state.fault=fault;state.cancelled=fault=='cancelled'
    result=ui_act.prepare_to('main_hud',grab=state.grab,click=state.click,native_only=True,
        read_stp=lambda:0,sleep_fn=lambda _:None)
    assert not result.ok and state.page=='menu'
    assert len(state.clicks)==(0 if fault=='cancelled' else 1)


def test_keyword_pid_matches_its_paired_process_even_without_window(scene,monkeypatch):
    state=install_scene(monkeypatch,entry_menu=True)
    assert repair_dialog._npc_keyword_view() is not None
    state.native['game_pid']=88
    assert repair_dialog._npc_keyword_view() is None
    assert not state.clicks
