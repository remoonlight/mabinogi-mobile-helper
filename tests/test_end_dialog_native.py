import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import repair_dialog as repair
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers import ui_stack
from test_keyword_current_schema import current_menu,read_current
from test_map_blockers_native import scene

FRAME = ClientGeometry((1440,1920))


@pytest.fixture
def menu(current_menu,monkeypatch):
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('NPC end requested image matching'))
    source=current_menu
    native=read_current(source)
    assert native=={k:v for k,v in source['fact'].items() if k not in {'game_pid','process_identity'}}
    native.update(game_pid=source['fact']['game_pid'],process_identity=source['fact']['process_identity'])
    state=NS(data=native,identity=copy.deepcopy(native['process_identity']),fault='',reads=0,pid=native['game_pid'])
    class Reader:
        def read(self,**kwargs):
            state.reads+=1
            names=['HudUIStepState']
            if state.fault=='covered' or state.fault=='changed_stack' and state.reads%2==0:names+=['UnknownPopup']
            return ui_stack.UiStackSnap(names=names,ready=state.fault!='unready',
                sampled_ts=time.time()+(-10 if state.fault=='stale' else 10 if state.fault=='future' else 0),
                process_identity=state.identity,error='busy' if state.fault=='stack_error' else '')
        def read_dialogue_ui(self):return state.data
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',Reader)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd',lambda _:state.pid)
    return state


@pytest.mark.parametrize('with_frame',[True,False])
def test_historical_raw_MMML_end_uses_actual_model_event_and_geometry(menu,monkeypatch,with_frame):
    hit=repair.find_end_dialog_btn(FRAME if with_frame else None,
        win=NS(hwnd=123,width=1920,height=1440))
    assert hit and (hit.cx,hit.cy)==(1138,1337)
    assert menu.data['buttons']['結束對話']['keyword_id']==140567


@pytest.mark.parametrize('fault',['missing','disabled','label','model','ambiguous','stale','future','unready',
    'covered','changed_stack','process','window','identity','stack_error','error','diagnostic'])
def test_unverified_end_never_uses_strong_images_or_ocr(menu,monkeypatch,fault):
    menu.fault=fault
    if fault=='missing':menu.data=None
    elif fault=='disabled':menu.data['buttons']['結束對話']['usable']=False
    elif fault=='label':menu.data['buttons'].pop('結束對話')
    elif fault=='model':menu.data['models'].remove('結束對話')
    elif fault=='ambiguous':
        menu.data['models'].append('结束对话');menu.data['buttons']['结束对话']=copy.deepcopy(menu.data['buttons']['結束對話'])
    elif fault=='process':menu.identity={**menu.identity,'birth':0}
    elif fault=='window':menu.pid+=1
    elif fault=='identity':menu.data['identity'][0]=0
    elif fault=='error':menu.data['error']='changed'
    elif fault=='diagnostic':menu.data['diagnostic_only']=True
    assert repair.find_end_dialog_btn(FRAME,win=NS(hwnd=123,width=1920,height=1440)) is None


def test_end_observation_needs_no_repair_entry_in_same_menu(menu):
    menu.data['models']=['結束對話'];menu.data['buttons']={'結束對話':menu.data['buttons']['結束對話']}
    assert repair.npc_end_dialog_visible(FRAME)


def test_cancel_during_end_model_read_never_dispatches(menu,monkeypatch):
    stopped=[False];read=repair._npc_keyword_view
    def view(*a):
        native=read(*a);stopped[0]=True;return native
    monkeypatch.setattr(repair,'_npc_keyword_view',view)
    monkeypatch.setattr(repair,'op_cancelled',lambda:stopped[0])
    monkeypatch.setattr(repair,'click_client',lambda *a,**k:pytest.fail('cancelled end dispatched'))
    assert repair.click_end_dialog(NS(hwnd=123,width=1920,height=1440),None) is None


@pytest.mark.parametrize('refused',[False,True])
def test_map_end_uses_historical_MMML_geometry_before_OCR(scene,current_menu,monkeypatch,refused):
    from mm_assist.config import AppConfig
    from mm_assist.nav import map_atlas as maps
    state,win=scene;state.skip['present']=False
    state.end={**read_current(current_menu),'game_pid':state.skip['game_pid'],
        'process_identity':state.skip['process_identity'],
        'fixture_adapter':'historical_MMML_end_with_declared_current_scene_process_context'}
    def click(*a,**k):
        state.clicks.append((a[1],a[2]))
        if not refused:state.end=None
        return not refused
    monkeypatch.setattr(maps,'_click',click)
    assert maps.dismiss_pre_map_blockers(AppConfig(),win)==win
    assert state.clicks==[(1138,1337)] and state.grabs==(1 if refused else 2)


@pytest.mark.parametrize('present',[False,True])
def test_repair_tail_verifies_formal_native_HUD_without_losing_reader_methods(monkeypatch,present):
    from synthetic_hud_facts import install_hud
    install_hud(monkeypatch,visible=lambda:present)
    frame=FRAME;win=NS(hwnd=123,width=1920,height=1440)
    monkeypatch.setattr(repair,'op_cancelled',lambda:False)
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('tail verifier used image'))
    monkeypatch.setattr(repair,'wait_hud_after_npc_dismiss',lambda *a,**kw:kw['verify_hud'](frame))
    assert repair._wait_leave_dialog(None,win)[1] is present
