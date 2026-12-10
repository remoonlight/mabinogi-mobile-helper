import copy
import json
import time
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import AppConfig
from mm_assist.memory import process
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def route(monkeypatch):
    directory=Path(__file__).parent/'fixtures/prefab_controls'
    world=json.loads((directory/'map_place_current_20261208.json').read_text('utf8'))
    town=json.loads((directory/'map_pan_current_20261208.json').read_text('utf8'))
    assert world['before']['process_identity']==town['before']['process_identity']
    win=WindowInfo(**world['window']);image=np.zeros((win.height,win.width,3),np.uint8)
    state=NS(world=world,town=town,win=win,image=image,clicks=[],drags=[],released=0,
        inside=False,clock=0.,fault='',reads=0,offscreen=False,dx=0.,dy=0.,changed=False,origin=(2200.,674.))
    names={field.name for field in fields(ui_stack.UiStackSnap)}
    def snapshot(**kwargs):
        row=copy.deepcopy((town if state.inside else world)['before'])
        if state.changed:row['map_view']['resource_name']='WorldMap@v1_5'
        row['sampled_ts']=time.time();row['map_identity']=tuple(row['map_identity'])
        return ui_stack.UiStackSnap(**{k:v for k,v in row.items() if k in names})
    def marker(width,height,**kwargs):
        state.reads+=1
        if state.fault=='missing':return None
        fact=copy.deepcopy(world['samples'][0]['fact'])
        if state.changed:fact['fixture_adapter']='declared_resource_changed_after_input'
        if state.fault=='wrong_name':fact['place_name']='班克爾'
        if state.fault=='size':fact['screen_size']=[1600,1200]
        if state.fault=='paired':fact['rectangles'][0][0]+=state.reads
        if state.offscreen:
            fact['fixture_adapter']='declared_offscreen_place_and_pan_response'
            rect=[state.origin[0]+state.dx,state.origin[1]+state.dy,93.6,93.6]
            if state.fault=='prepan_change' and state.reads>=3:rect[0]+=1
            fact['rectangles']=[rect];fact['pan']['blockers']=[]
            fact['buttons']['杜巴頓'].update(rect=rect,usable=0<=rect[0] and rect[0]+rect[2]<=width)
        if state.fault=='disabled':fact['buttons']['杜巴頓']['usable']=False
        return fact
    def click(window,x,y):
        state.clicks.append((x,y))
        if state.fault=='refused':return False
        if state.fault=='other_world':state.changed=True
        elif state.fault!='unchanged' and not(state.fault=='ten_pan_two_clicks' and len(state.clicks)==1):state.inside=True
    def drag(window,**step):
        state.drags.append(step)
        if state.fault=='wrong_direction':state.dx-=step['dx'];state.dy-=step['dy']
        elif state.fault=='tiny_progress' or state.fault=='ten_pan_two_clicks' and len(state.drags)<10:state.dx-=2
        else:state.dx+=step['dx'];state.dy+=step['dy']
        if state.fault=='changed_after_pan':state.changed=True
    def release():state.released+=1
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:NS(read=snapshot,read_map_place_ui=marker))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda hwnd:world['before']['process_identity']['pid'])
    monkeypatch.setattr(maps,'_grab_map_frame',lambda *a,**kw:(win,image))
    monkeypatch.setattr(maps,'refresh_window',lambda window:window)
    monkeypatch.setattr(maps,'_click_norm',click)
    monkeypatch.setattr(maps,'_drag_map',drag)
    monkeypatch.setattr(maps,'_map_ui_settle',lambda kind:.1)
    monkeypatch.setattr(maps.time,'monotonic',lambda:state.clock)
    monkeypatch.setattr(maps.time,'sleep',lambda seconds:setattr(state,'clock',state.clock+seconds))
    monkeypatch.setattr(maps,'check_abort',lambda:None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',release)
    def forbidden(*a,**kw):pytest.fail('native continent consumed image/OCR')
    monkeypatch.setattr(maps,'snap',forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    state.run=lambda:maps.continent_pixel_enter_dubarton(AppConfig(),win,lines=[],img=image)
    return state


def test_actual_place_fact_drives_one_click_and_independent_native_town_result(route):
    result=route.run()
    assert result['ok'] and result['stage']=='continent_enter' and result['near']=='memory'
    assert route.clicks==[(906/1920,720/1440)] and not route.drags and route.released==1


@pytest.mark.parametrize('fault',['missing','disabled','wrong_name','paired','size','prepan_change'])
def test_missing_or_changed_native_place_never_uses_castle_or_atlas_fallback(route,fault):
    route.fault=fault;route.offscreen=fault=='prepan_change'
    result=route.run()
    assert not result['ok'] and not route.clicks and not route.drags and route.released==1


def test_native_input_refusal_stops_without_second_city_attempt(route):
    route.fault='refused';result=route.run()
    assert not result['ok'] and result['stage']=='guard'
    assert len(route.clicks)==1 and not route.drags and route.released==1


def test_same_world_rechecks_native_marker_and_stops_after_two_clicks(route):
    route.fault='unchanged';result=route.run()
    assert not result['ok'] and result['stage']=='continent_enter'
    assert len(route.clicks)==2 and route.reads>=6 and not route.drags


def test_other_world_after_city_click_never_allows_retry(route):
    route.fault='other_world';result=route.run()
    assert not result['ok'] and len(route.clicks)==1 and not route.drags


def test_offscreen_place_uses_native_pan_then_current_visible_geometry(route):
    route.offscreen=True;result=route.run()
    assert result['ok'] and len(route.drags)==2 and len(route.clicks)==1
    assert route.drags[0]['dx']<0 and route.released==1


@pytest.mark.parametrize('pan_available',[True,False])
def test_captured_bottom_city_point_pans_to_safe_area_before_any_city_click(route,monkeypatch,pan_available):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/map_place_edge_20261209.json').read_text('utf8'))
    assert source['snapshots'][0]['validations']==[True] and source['input_count']==0
    button=source['fact']['buttons']['杜巴頓']
    assert button['usable'] is True
    x,y,w,h=button['rect']
    assert (round(x+w/2),round(y+h/2))==(960,1317)
    route.offscreen=True;route.origin=(x,y)
    if not pan_available:monkeypatch.setattr(maps,'_map_pan_step',lambda *a:None)
    result=route.run()
    if pan_available:
        assert result['ok'] and len(route.drags)==len(route.clicks)==1
        assert route.drags[0]['dy']<0 and route.drags[0]['dx']==0
        assert route.clicks==[(.5,957/1440)]
    else:
        assert not result['ok'] and not route.drags and not route.clicks
    assert route.released==1


def test_ten_pan_budget_keeps_both_independently_verified_city_click_attempts(route):
    route.offscreen=True;route.fault='ten_pan_two_clicks';result=route.run()
    assert result['ok'] and len(route.drags)==10 and len(route.clicks)==2 and route.released==1


@pytest.mark.parametrize('fault',['wrong_direction','changed_after_pan','tiny_progress'])
def test_native_pan_rechecks_progress_resource_and_ten_gesture_budget(route,fault):
    route.offscreen=True;route.fault=fault;result=route.run()
    assert not result['ok'] and not route.clicks
    assert len(route.drags)==(10 if fault=='tiny_progress' else 1) and route.released==1


def test_map_click_wrappers_preserve_input_refusal(monkeypatch):
    win=WindowInfo(1,'declared',0,0,1920,1440);calls=[]
    monkeypatch.setattr(maps,'click_client',lambda *a,**kw:calls.append((a,kw)) or False)
    monkeypatch.setattr(maps,'_steal_focus_allowed',lambda:False)
    monkeypatch.setattr(maps,'prefer_visible_clicks',lambda:False)
    monkeypatch.setattr(maps,'check_abort',lambda:None)
    assert maps._click_norm(win,.5,.5) is False
    assert len(calls)==1
