import copy
import hashlib
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import AppConfig,ROOT
from mm_assist.life_execute import repair_dialog as repair
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from synthetic_hud_facts import install_hud
from test_keyword_current_schema import read_current,replay_keywords


@pytest.fixture
def quest(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/mmml_controls/quest_offer_current_20261208.json').read_text('utf8'))
    captures=[]
    for entry in row['captures']:
        raw=(ROOT/entry['path']).read_bytes();assert hashlib.sha256(raw).hexdigest()==entry['sha256']
        captures.append(json.loads(raw))
    assert captures[0]['before']['process_identity']==captures[1]['before']['process_identity']
    assert captures[0]['snapshots'][0]['validations']==[True,True]
    assert captures[1]['snapshots'][0]['validations']==[True]
    assert row['capture_source']=='064f6ff0973b09d9' and row['metadata_source']=='c614433b67d58e8e'
    return replay_keywords(monkeypatch,row)


@pytest.fixture
def scene(quest,monkeypatch):
    fact=read_current(quest);assert fact
    fact.update(game_pid=quest['fact']['game_pid'],process_identity=quest['fact']['process_identity'])
    state=NS(data=fact,shown=True,fault='',reads=0,clicks=[],grabs=0,pid=fact['game_pid'],refused=False)
    win=WindowInfo(123,'declared-quest',0,0,1920,1440);frame=np.zeros((1440,1920,3),np.uint8)
    class Reader:
        def read(self,**kwargs):
            state.reads+=1;names=list(quest['names']) if state.shown else ['TutorialTooltipUIState']
            if state.fault=='covered' or state.fault=='changed_stack' and state.reads%2==0:names+=['UnknownPopup']
            return ui_stack.UiStackSnap(names=names,ready=state.fault!='unready',
                error='busy' if state.fault=='stack_error' else '',
                sampled_ts=time.time()+(-10 if state.fault=='stale' else 10 if state.fault=='future' else 0),
                process_identity=copy.deepcopy(quest['fact']['process_identity']))
        def read_dialogue_ui(self):return copy.deepcopy(state.data) if state.shown else None
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',Reader)
    install_hud(monkeypatch,lambda:not state.shown,base=True)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd',lambda _:state.pid)
    monkeypatch.setattr(repair,'click_skip_dialog',lambda *a,**kw:False)
    monkeypatch.setattr('mm_assist.perception.network_retry.observe_network_retry',lambda *a,**kw:None)
    monkeypatch.setattr(maps,'_steal_focus_allowed',lambda:False)
    def grab(*args,**kwargs):state.grabs+=1;return win,frame
    def click(window,x,y,**kwargs):
        state.clicks.append((x,y))
        if not state.refused:state.shown=False
        return not state.refused
    monkeypatch.setattr(maps,'_foreground_grab',grab)
    monkeypatch.setattr(maps,'_click',click)
    monkeypatch.setattr(maps.time,'sleep',lambda _:None)
    monkeypatch.setattr('mm_assist.nav.compat.check_abort',lambda:None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    monkeypatch.setattr('mm_assist.safety.input.press_escape',lambda *a,**kw:pytest.fail('quest used escape'))
    return state,win,frame


@pytest.mark.parametrize('pixels',[False,True])
def test_actual_quest_keyword_model_event_and_geometry_need_no_ocr(quest,scene,pixels):
    state,win,frame=scene;expected={k:v for k,v in quest['fact'].items() if k not in {'game_pid','process_identity'}}
    assert read_current(quest)==expected
    hit=repair._npc_keyword_hit(('之後再做',),frame if pixels else None,win=win)
    assert hit and (hit.cx,hit.cy)==(1024,1337)
    assert quest['fact']['buttons']['之後再做']['keyword_id']==140934
    assert state.clicks==[]


@pytest.mark.parametrize('refused',[False,True])
def test_pre_map_dismisses_current_quest_once_then_observes_new_page(scene,monkeypatch,refused):
    state,win,_=scene;state.refused=refused
    assert maps.dismiss_pre_map_blockers(AppConfig(),win)==win
    assert state.clicks==[(1024,1337)]
    assert state.grabs==(1 if refused else 2)
    assert state.shown is refused


@pytest.mark.parametrize('fault',['missing','disabled','label','model','ambiguous','stale','future','unready',
    'covered','changed_stack','process','window','identity','stack_error','error','diagnostic'])
def test_invalid_quest_cannot_reach_legacy_ocr_or_calibrated_click(scene,fault):
    state,win,_=scene;state.fault=fault;fact=state.data
    if fault=='missing':state.data=None
    elif fault=='disabled':fact['buttons']['之後再做']['usable']=False
    elif fault=='label':fact['buttons']={'接受':fact['buttons']['接受']}
    elif fault=='model':fact['models']=['接受']
    elif fault=='ambiguous':
        fact['models'].append('結束對話');fact['buttons']['結束對話']=copy.deepcopy(fact['buttons']['之後再做'])
    elif fault=='process':fact['process_identity']={**fact['process_identity'],'birth':0}
    elif fault=='window':state.pid+=1
    elif fault=='identity':fact['identity'][0]=0
    elif fault=='error':fact['error']='changed'
    elif fault=='diagnostic':fact['diagnostic_only']=True
    maps.dismiss_pre_map_blockers(AppConfig(),win)
    assert state.clicks==[]


def test_pause_after_keyword_read_prevents_quest_dispatch(scene,monkeypatch):
    state,win,_=scene;stopped=[False];original=repair._npc_keyword_view
    def read(*args,**kwargs):
        native=original(*args,**kwargs);stopped[0]=True;return native
    monkeypatch.setattr(repair,'_npc_keyword_view',read)
    def check():
        if stopped[0]:raise RuntimeError('declared-pause-after-keyword')
    monkeypatch.setattr('mm_assist.nav.compat.check_abort',check)
    with pytest.raises(RuntimeError,match='declared-pause-after-keyword'):
        maps.dismiss_pre_map_blockers(AppConfig(),win)
    assert state.clicks==[]
