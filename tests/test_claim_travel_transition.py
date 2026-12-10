import numpy as np
import pytest

from mm_assist.life_execute import medicine_process as mp, ui_act, ui_logic
from mm_assist.life_plan.types import ExecuteResult
from mm_assist.perception import process_sense
from mm_assist.platform.capture import CaptureUnavailable
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests


@pytest.mark.parametrize('case',['stable','blackout','cancel','timeout','other_error','unknown_stop','moving'])
def test_claim_preserves_one_travel_across_transient_idle_and_render_loss(monkeypatch,case):
    reset_stage_gates_for_tests()
    clock=[0.0];state={'on_fac':True,'go':True,'travel':False};clicks=[];reopened=[];issued=[]
    monkeypatch.setattr(mp,'operation_wall_time',lambda:clock[0])
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_act,'pump_wait_aborted',lambda:case=='cancel' and clock[0]>=2)
    if case in {'timeout','unknown_stop','moving'}:monkeypatch.setattr(mp,'WAIT_WALK_S',3.0)
    monkeypatch.setattr(ui_act,'stack_has_common_popup',lambda *a,**k:False)
    monkeypatch.setattr(ui_act,'stack_has_facility_recipe',lambda *a,**k:False)
    monkeypatch.setattr(ui_act,'stack_has_facility_result',lambda *a,**k:len(clicks)==2)
    monkeypatch.setattr(ui_act,'dismiss_facility_result',lambda *a,**k:None)
    monkeypatch.setattr(process_sense,'detect_facility_page',lambda *a,**k:
                        {'ok':state['on_fac'],'facility':'metal' if state['on_fac'] else ''})
    monkeypatch.setattr(process_sense,'locate_go_equip',lambda *a,**k:
                        {'ok':True,'click_client':[240,320]} if state['go'] and state['on_fac'] else {'ok':False})
    monkeypatch.setattr(process_sense,'locate_claim_all',lambda *a,**k:
                        {'ok':True,'click_client':[80,1200]} if not state['go'] and state['on_fac'] else {'ok':False})
    monkeypatch.setattr(ui_logic,'read_inspect_page',lambda **k:'facility:metal' if state['on_fac'] else 'main_hud')
    monkeypatch.setattr(ui_logic,'resolve_ui_node',lambda **k:
                        ui_logic.UiWhere('facility:metal' if state['on_fac'] else 'main_hud',1,0,0,'mem',
                                         facility_id='metal' if state['on_fac'] else ''))
    def reopen(*a,**k):
        reopened.append(clock[0])
        assert clock[0]>=6.0-1e-6
        state.update(on_fac=True,go=False)
        return ExecuteResult(True,'at_node','facility')
    monkeypatch.setattr(ui_act,'prepare_to',reopen)
    def grab():
        if case=='other_error' and state['travel']:raise RuntimeError('unrelated execution failure')
        if state['travel'] and (case=='timeout' or case=='blackout' and .4<=clock[0]<.8):
            raise CaptureUnavailable('PrintWindow 失败或黑屏，不能使用可能过期的客户区表面')
        return np.zeros((64,64,3),np.uint8)
    def click(x,y):
        clicks.append((x,y))
        if (x,y)==(240,320):state.update(on_fac=False,travel=True)
        return True
    def stop():
        if case=='unknown_stop':return None
        if case=='moving':return 1
        return 0 if 1<=clock[0]<1.4 or clock[0]>=4 else 1
    result=mp.execute_facility_claim(facility='metal',items={},grab=grab,do_click=click,
        sleep_fn=lambda s:clock.__setitem__(0,clock[0]+s),read_stp=stop,defer_completion=True,
        on_action_issued=lambda:issued.append(clock[0]))
    if case in {'stable','blackout'}:
        assert result.ok and result.action_issued
        assert clicks==[(240,320),(80,1200)] and len(issued)==1
        assert len(reopened)==1 and reopened[0]>=6.0-1e-6
    else:
        assert result.status=={'cancel':'cancel','timeout':'walk_timeout','other_error':'error','unknown_stop':'walk_timeout','moving':'walk_timeout'}[case]
        assert not result.action_issued and clicks==[(240,320)] and issued==[] and reopened==[]
    reset_stage_gates_for_tests()
