import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute.ui_act import click_spot
from mm_assist.life_plan import bar_ui, controller
from mm_assist.life_plan.action_finish import StpSample
from mm_assist.life_plan.types import ExecuteResult, PlanItem
from mm_assist.memory.readers import ui_stack
from mm_assist.safety import autofarm_gates as gates, input as inputs, lease
from test_network_wait import waiting


@pytest.mark.parametrize('kind',['gather','feed','claim','repair'])
def test_pump_relocates_unbound_target_after_network_without_losing_plan(waiting,monkeypatch,kind):
    w=waiting;first=PlanItem('p1',kind,kind);w.items[:]=[first,PlanItem('p2','gather','next')]
    controller.start_life(snapshot=controller.get_controller().snapshot,now=1000,pause_on_failure=False)
    bar_ui.reset_recovery_for_tests();bar_ui.reset_pump_settle();gates.reset_stage_gates_for_tests()
    win=NS(hwnd=123,width=w.clear.shape[1],height=w.clear.shape[0]);captures=[];reads=[];clicks=[];authorized=[]
    point=[10,10]
    def capture(*a):
        captures.append(w.clock[0])
        if len(captures)==1:return w.clear
        if w.clock[0]<4:return w.toast
        point[:]=[80,90]
        return w.clear
    monkeypatch.setattr(w.m,'_capture',capture)
    monkeypatch.setattr('mm_assist.life_execute.attendance.handle_attendance',lambda *a:False)
    monkeypatch.setattr(bar_ui,'_execution_page_ready',lambda *a:True)
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',lambda *a,**k:StpSample(0,time.time(),123,True))
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:NS(read=lambda **kw:ui_stack.UiStackSnap(
        ready=True,names=['TutorialTooltipUIState'],sampled_ts=time.time())))
    monkeypatch.setattr('mm_assist.jobs.bar.click_owner_block_reason',lambda:'')
    monkeypatch.setattr(lease,'require_action',lambda *a,**k:authorized.append(w.clock[0]))
    def click(x,y):
        inputs._guard_before_input('click',win,method='sendinput',client_xy=(x,y))
        clicks.append((x,y));return True
    def execute(item,**kwargs):
        xy=tuple(point);reads.append((item.id,xy,w.clock[0]))
        result=click_spot(click,xy,kind,stage='relocate_'+kind,wait_refresh=False,on_dispatch=kwargs['on_action_issued'])
        return result or ExecuteResult(False,'action_pending',action_issued=True)
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',execute)
    try:
        bar_ui.pump_life_once(None,win)
        state=controller.get_controller()
        assert clicks==[] and authorized==[]
        assert state.current==first and state.queue==w.items and state.running and not state.paused
        assert state.pending_action is None and state.fail_n==0
        assert reads==[('p1',(10,10),0.)] and w.clock[0]==pytest.approx(4.)
        assert not gates._stage_counts.get('relocate_'+kind,0)
        bar_ui.pump_life_once(None,win)
        state=controller.get_controller()
        assert reads==[('p1',(10,10),0.),('p1',(80,90),4.)]
        assert clicks==[(80,90)] and authorized==[4.]
        assert state.life_started_at==1000
        if kind=='gather':
            assert state.pending_action is not None and state.current==first
            bar_ui.pump_life_once(None,win)
            assert clicks==[(80,90)] and len(reads)==2
        else:
            assert state.current.id=='p2' and state.pending_action is None
    finally:
        bar_ui.reset_recovery_for_tests();bar_ui.reset_pump_settle();gates.reset_stage_gates_for_tests()
