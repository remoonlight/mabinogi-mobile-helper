import copy
import json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import AppConfig
from mm_assist.life_execute import repair_dialog as repair
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from synthetic_repair_controls import install_repair_control


@pytest.fixture
def scene(monkeypatch):
    skip=install_repair_control(monkeypatch,'repair_skip')
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/network_retry_20261206.json').read_text('utf-8'))
    state=NS(skip=skip,network={**source['fact'],'present':False},end=None,clicks=[],grabs=0,refused=False)
    win=WindowInfo(123,'synthetic',0,0,1920,1440)
    frame=np.zeros((1440,1920,3),np.uint8)
    factory=ui_stack.shared_ui_stack_reader
    def reader():
        r=factory()
        read=r.read
        def stack(**kw):
            snap=read(**kw)
            if not state.skip['present']:snap.names=['HudUIStepState']
            return snap
        r.read=stack
        r.read_network_ui=lambda *a,**k:copy.deepcopy(state.network)
        r.read_dialogue_ui=lambda:copy.deepcopy(state.end) if not state.skip['present'] else None
        return r
    def grab(*a,**k):state.grabs+=1;return win,frame
    def click(w,x,y,**k):
        state.clicks.append((x,y))
        if not state.refused:state.skip['present']=state.network['present']=False
        return not state.refused
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',reader)
    monkeypatch.setattr(maps,'_steal_focus_allowed',lambda:False)
    monkeypatch.setattr(maps,'_foreground_grab',grab)
    monkeypatch.setattr(maps,'_click',click)
    monkeypatch.setattr(repair,'click_client',click)
    monkeypatch.setattr(repair,'op_cancelled',lambda:False)
    monkeypatch.setattr(maps.time,'sleep',lambda _:None)
    monkeypatch.setattr('mm_assist.nav.compat.check_abort',lambda:None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    return state,win


@pytest.mark.parametrize('kind',['skip','network'])
def test_native_blocker_is_clicked_before_ocr_and_followed_by_fresh_page(scene,kind,monkeypatch):
    state,win=scene
    if kind=='network':
        from test_native_network_retry import arena
        from mm_assist.memory.readers.network_ui import read_network_dialog
        source,_,_=arena(monkeypatch)
        state.skip['present']=False
        state.network=read_network_dialog(1,1,1,1920,1440,budget_s=2)
        assert state.network==source['fact']
    assert maps.dismiss_pre_map_blockers(AppConfig(),win)==win
    assert state.clicks==([(1050,620)] if kind=='skip' else [(1130,1296)])
    assert state.grabs==2


@pytest.mark.parametrize('fault',['missing','disabled','identity','process','window','profile'])
def test_invalid_skip_never_uses_old_ocr_or_calibration_coordinates(scene,fault):
    state,win=scene
    if fault=='missing':state.skip['present']=False
    elif fault=='disabled':state.skip['buttons']['跳過對話']['usable']=False
    elif fault=='identity':state.skip['identity'][0]=0
    elif fault=='process':state.skip['process_identity']={'pid':88}
    elif fault=='window':state.skip['game_pid']=88
    elif fault=='profile':state.skip['profile']='repair_confirm'
    maps.dismiss_pre_map_blockers(AppConfig(),win)
    assert not state.clicks and state.grabs==1


def test_unknown_network_model_stops_before_ocr_or_input(scene):
    from mm_assist.life_plan.game_stop import FrameUnavailable
    state,win=scene;state.network=None
    with pytest.raises(FrameUnavailable):maps.dismiss_pre_map_blockers(AppConfig(),win)
    assert not state.clicks


def test_skip_input_refusal_never_uses_old_coordinates(scene):
    state,win=scene;state.refused=True
    maps.dismiss_pre_map_blockers(AppConfig(),win)
    assert state.clicks==[(1050,620)] and state.grabs==1


def test_native_skip_then_menu_end_uses_next_frame(scene,monkeypatch):
    state,win=scene
    from synthetic_npc_keywords import add_end_keyword
    state.end=add_end_keyword({'profile':'npc_keywords','present':True,'game_pid':state.skip['game_pid'],
        'process_identity':state.skip['process_identity'],'screen_size':[1920,1440],
        'identity':[0x10000,0x20000,0x30000,0x40000,0x50000,1,0x60000],'models':[],'buttons':{}})
    click=maps._click
    def end(*a,**k):
        click(*a,**k)
        state.end=None
    monkeypatch.setattr(maps,'_click',end)
    maps.dismiss_pre_map_blockers(AppConfig(),win)
    assert state.clicks==[(1050,620),(1138,1337)]
    assert state.grabs==3
