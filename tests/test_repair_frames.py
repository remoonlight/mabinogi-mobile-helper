from pathlib import Path
import time
from types import SimpleNamespace as NS

import cv2
import numpy as np
import pytest

from mm_assist.life_execute import repair_dialog as dialog, ui_recover
from mm_assist.life_execute.ui_logic import UiWhere
from mm_assist.life_plan import anomalies
from mm_assist.life_plan.game_stop import ClientGeometry
from test_npc_goodbye_native import consumer, current


@pytest.mark.parametrize('size',[(1920,1440),(1280,960)])
def test_default_repair_sampling_refreshes_client_geometry(monkeypatch,size):
    win=NS(hwnd=123,width=640,height=480);calls=[]
    def refresh(window):
        calls.append(window)
        return NS(hwnd=123,width=size[0],height=size[1])
    monkeypatch.setattr(dialog,'refresh_window',refresh)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:pytest.fail('repair sampled pixels'))
    current,frame,lines=dialog._snap_frame(None,win)
    assert isinstance(frame,ClientGeometry) and frame.shape==(size[1],size[0])
    assert (current.width,current.height)==size and lines==[] and calls==[win]


@pytest.mark.parametrize('shape',[(1440,1920),(960,1280),(1440,1920,3)])
def test_goodbye_geometry_keeps_current_native_binding_and_size_checks(consumer,shape):
    frame=ClientGeometry(shape)
    point=dialog.locate_npc_goodbye_click(frame)
    assert point==((960,720) if shape==(1440,1920) else None)
    assert consumer.calls==(2 if point else 0)


@pytest.mark.parametrize('fault',['unready','covered','stack_changed','stale','window_pid','raycast'])
def test_goodbye_geometry_cannot_authorize_invalid_native_control(consumer,fault):
    if fault=='raycast':
        from mm_assist.memory.readers import button_hits, repair_intro
        graphic=consumer.row['fact']['buttons'][repair_intro.ADVANCE]['graphic']
        consumer.put(graphic+button_hits.load_config()['offsets']['Graphic.m_RaycastTarget'],'<?',False)
    else:consumer.fault=fault
    assert dialog.locate_npc_goodbye_click(ClientGeometry((1440,1920))) is None


@pytest.fixture
def recovery(monkeypatch):
    win=NS(hwnd=123,width=640,height=480);clicks=[];reads=[];refreshed=[]
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    monkeypatch.setattr('mm_assist.safety.input.check_abort',lambda:None)
    monkeypatch.setattr('mm_assist.tool_repair.op_cancelled',lambda:False)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:pytest.fail('native recovery sampled pixels'))
    monkeypatch.setattr('mm_assist.life_execute.ui_nav._verify_late_edges',lambda *a,**k:None)
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',lambda:NS(fresh=False,stp=None,timestamp=0))
    def run(size=(1920,1440),fault='',grab=None):
        def refresh(current):
            assert current is win
            refreshed.append(size)
            return NS(width=size[0],height=size[1])
        monkeypatch.setattr('mm_assist.platform.window.refresh_window',refresh)
        def resolve(frame):
            assert isinstance(frame,ClientGeometry) and frame.shape==(size[1],size[0])
            reads.append(frame)
            native={'profile':'inventory','src':'unity_collection','screen_size':[1920,1440],
                'buttons':{'關閉':{'present':True,'usable':True,'rect':[1800,20,80,80]}}}
            if fault=='disabled':native['buttons']['關閉']['usable']=False
            if clicks:return UiWhere('main_hud',0,0,0,'direct+mem',stack_ready=True,stack_sampled_ts=time.time(),mmml_view={'profile':'hud'})
            return UiWhere('inventory',None,None,1 if fault=='busy' else None,'direct+mem',stack_ready=True,
                stack_sampled_ts=time.time()-(20 if fault=='stale' else 0),
                stack_names=['ClickShieldUIState'] if fault=='covered' else ['EquipmentInventoryUIInstance'],mmml_view=native)
        return ui_recover.recover_once('btn_unstable',win=win,native_only=True,grab=grab,resolve=resolve,
            click=lambda *xy:clicks.append(xy) or True,press_esc=lambda:pytest.fail('inventory close used Esc'),sleep_fn=lambda _:None)
    return run,clicks,reads,refreshed


@pytest.mark.parametrize('size,point',[((1920,1440),(1840,60)),((1280,960),(1227,40))])
def test_default_native_recovery_closes_inventory_and_verifies_new_hud(recovery,size,point):
    run,clicks,reads,refreshed=recovery
    result=run(size)
    assert result['ok'] and result['action']=='close_inventory' and not result['esc_sent']
    assert clicks==[point] and len(reads)==len(refreshed)==2


@pytest.mark.parametrize('fault',['disabled','busy','stale','covered'])
def test_default_recovery_geometry_does_not_authorize_unconfirmed_input(recovery,fault):
    run,clicks,reads,refreshed=recovery
    result=run(fault=fault)
    assert not result['ok'] and not result['esc_sent'] and not clicks
    assert len(reads)==len(refreshed)==1


def test_recovery_explicit_sampler_still_takes_priority(recovery,monkeypatch):
    run,clicks,reads,refreshed=recovery;frame=ClientGeometry((1440,1920))
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',lambda *a:pytest.fail('explicit sampler refreshed'))
    assert run(grab=lambda:frame)['ok'] and clicks==[(1840,60)]
    assert reads==[frame,frame] and not refreshed


@pytest.mark.parametrize('context',['window','missing_window','capture_error','provided_pixels'])
def test_geometry_failure_evidence_uses_real_capture_backend(monkeypatch,context):
    win=None if context=='missing_window' else NS(hwnd=123)
    frame=np.full((240,320,3),41,np.uint8) if context=='provided_pixels' else ClientGeometry((240,320))
    calls=[]
    def capture(current):
        assert current is win
        calls.append(current)
        if context=='capture_error':raise OSError('capture unavailable')
        return np.full((240,320,3),73,np.uint8)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',capture)
    saved=anomalies.cache_fail_shot(win,frame=frame,tag='geometry_test')
    assert calls==([win] if context in {'window','capture_error'} else [])
    if context in {'missing_window','capture_error'}:assert saved==''
    else:
        assert Path(saved).is_file()
        pixels=cv2.imread(saved)
        assert pixels.shape==(240,320,3) and np.all(pixels==(41 if context=='provided_pixels' else 73))


def test_default_repair_exit_samples_geometry_and_verifies_after_native_dismiss(monkeypatch):
    from synthetic_goodbye import install_goodbye
    from synthetic_hud_facts import install_hud
    from mm_assist.safety import autofarm_gates as gates
    shown=[True];clicks=[];samples=[]
    install_hud(monkeypatch,lambda:not shown[0]);install_goodbye(monkeypatch,lambda:shown[0])
    monkeypatch.setattr(dialog,'op_cancelled',lambda:False)
    monkeypatch.setattr(dialog,'_repair_keyword_hit',lambda *a,**k:None)
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted',lambda:False)
    monkeypatch.setattr(dialog.time,'sleep',lambda _:None)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:pytest.fail('repair exit sampled pixels'))
    def click(win,x,y,**kwargs):
        clicks.append((x,y));shown[0]=False;return True
    monkeypatch.setattr(dialog,'click_client',click)
    original=dialog._grab_frame
    def sample(*args):
        win,frame=original(*args)
        assert isinstance(frame,ClientGeometry)
        samples.append(frame)
        return win,frame
    monkeypatch.setattr(dialog,'_grab_frame',sample)
    gates.reset_stage_gates_for_tests();token=dialog._GOODBYE_ESCAPE_AT.set(0.)
    try:
        win,left=dialog._wait_leave_dialog(None,NS(hwnd=123,width=1920,height=1440))
        assert left and clicks==[(960,720)] and len(samples)==2
        assert gates._stage_counts['npc_goodbye_dismiss']==0
    finally:
        dialog._GOODBYE_ESCAPE_AT.reset(token);gates.reset_stage_gates_for_tests()
