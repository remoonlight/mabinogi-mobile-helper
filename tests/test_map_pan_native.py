import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.config import AppConfig
from mm_assist.nav import map_atlas as maps
from mm_assist.memory import process
from mm_assist.memory.readers import map_ui
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def town(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/map_marker_current_20261208.json').read_text('utf8'))
    view=copy.deepcopy(source['fact']);view['rectangles']=[[2100.,1000.,93.6,93.6]]
    view['pan']={'enabled':True,'area':[0,0,1920,1440],'blockers':[],
        'identity':[0x10000+i*0x100 for i in range(8)],'fixture':'declared_pan_context'}
    state=NS(view=view,drags=[],clicks=[],fault='',released=0,card='',cancelled=False)
    win=WindowInfo(123,'offline',0,0,1920,1440)
    def current(window,**kwargs):
        if state.fault=='missing' or state.fault=='read_pending' and state.drags:return None
        fact=copy.deepcopy(state.view);x,y,w,h=fact['rectangles'][0]
        fact['buttons']['奈麗絲'].update(rect=[x,y,w,h],usable=0<=x and x+w<=1920 and 0<=y and y+h<=1440)
        return fact
    def drag(window,**step):
        state.drags.append(step)
        if state.fault=='guard':raise maps.GuardError('declared input refusal')
        if state.fault=='abort':state.cancelled=True
        direction=-1 if state.fault=='wrong_direction' else 0 if state.fault=='unchanged' else 1
        state.view['rectangles'][0][0]+=step['dx']*direction
        state.view['rectangles'][0][1]+=step['dy']*direction
        if state.fault=='target_changed':state.view['npc_sheet_id']+=1
        if state.fault=='map_changed':state.view['map_identity'][2]+=8
        if state.fault=='process_changed':state.view['process_identity']['birth']+=1
    def click(window,x,y):
        state.clicks.append((x,y));state.card='黛西' if state.fault=='wrong_card' else '奈麗絲'
    def check():
        if state.cancelled:raise maps.AbortRequested('declared cancellation')
    monkeypatch.setattr(maps,'refresh_window',lambda window:
        WindowInfo(123,'offline',0,0,1600,1200) if state.fault=='window_changed' and state.drags else window)
    monkeypatch.setattr(maps,'_map_target_view',current)
    monkeypatch.setattr(maps,'_drag_map',drag)
    monkeypatch.setattr(maps,'_click_norm',click)
    monkeypatch.setattr(maps,'_npc_card_view',lambda window:{'npc_name':state.card} if state.card else None)
    monkeypatch.setattr(maps,'_map_ui_settle',lambda *a:.01)
    monkeypatch.setattr(maps,'check_abort',check)
    def release():state.released+=1
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',release)
    for path in ['mm_assist.platform.match.match_template', 'mm_assist.nav.map_atlas.snap', 'mm_assist.nav.map_atlas._grab_map_frame', 'mm_assist.perception.game_frame.ensure_game_frame']:
        monkeypatch.setattr(path,lambda *a,**kw:pytest.fail('native town used image/OCR'))
    state.run=lambda:maps.town_pixel_click_npc(AppConfig(),win)
    return state


def test_offscreen_native_target_moves_then_opens_exactly_one_card(town):
    result=town.run()
    assert result['ok'] and result['verified'] and result['seek']=='memory'
    assert len(town.drags)==1 and len(town.clicks)==1
    assert town.drags[0]['dx']<0
    x,y=town.clicks[0]
    assert 0.08<=x<=.92 and .12<=y<=.88
    assert town.released==1


@pytest.mark.parametrize('fault',['missing','disabled','covered'])
def test_missing_or_blocked_native_pan_never_uses_old_seek_drags(town,fault):
    town.fault=fault
    if fault=='disabled':town.view['pan']['enabled']=False
    if fault=='covered':town.view['pan']['blockers']=[[0,0,1920,1440]]
    result=town.run()
    assert not result['ok'] and result['stage']=='npc_avatar_unverified'
    assert not town.drags and not town.clicks


@pytest.mark.parametrize('fault',['unchanged','wrong_direction','target_changed','map_changed','process_changed','read_pending','window_changed'])
def test_pan_requires_progress_and_same_target_before_any_followup_input(town,fault):
    town.fault=fault
    result=town.run()
    assert not result['ok'] and result['stage']=='drag'
    assert len(town.drags)==1 and not town.clicks
    assert town.released==1


@pytest.mark.parametrize('fault,stage',[('guard','guard'),('abort','aborted')])
def test_input_refusal_or_cancellation_preserves_single_gesture(town,fault,stage):
    town.fault=fault
    result=town.run()
    assert not result['ok'] and result['stage']==stage
    assert len(town.drags)==1 and not town.clicks
    assert town.released==1


def test_native_seek_keeps_eight_drag_limit_without_restarting(town):
    town.view['rectangles'][0][0]=100000
    result=town.run()
    assert not result['ok'] and result['stage']=='npc_avatar_unverified'
    assert len(town.drags)==8 and not town.clicks


def test_native_card_mismatch_does_not_repeat_click_or_pan(town):
    town.fault='wrong_card'
    result=town.run()
    assert not result['ok'] and not result['verified'] and result['blob']=='黛西'
    assert len(town.drags)==1 and len(town.clicks)==1


def test_drag_start_and_end_follow_current_empty_native_corridor(town):
    town.view['rectangles'][0]=[950.,1800.,93.6,93.6]
    town.view['pan']['blockers']=[[0,0,900,1440],[1000,0,920,1440]]
    step=maps._map_pan_step(town.view,WindowInfo(123,'offline',0,0,1920,1440))
    assert step
    x,y,dx,dy=step
    assert 900<x<1000 and 900<x+dx<1000
    assert 360<=y<=1080 and 120<=y+dy<=1320 and dy<0


def test_actual_hidden_map_marker_data_cannot_publish_drag_geometry(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/map_pan_inactive_20261208.json').read_text('utf8'))
    assert source['valid'] and not source['active_map_listener']
    assert source['component_facts']['hide_by_transition'] is True
    data={r['address']+i:v for r in source['checked_fields'] for i,v in enumerate(bytes.fromhex(r['hex']))}
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3));objects=source['objects']
    with pytest.raises(ValueError,match='map pan transition/binding'):
        map_ui._map_pan_context(o,objects['map']['address'],objects['handler']['address'],
            objects['marker_ui']['address'],o.link(objects['map']['address'],'mapImageUI'),
            0,None,None,False,[],1920,1440)
