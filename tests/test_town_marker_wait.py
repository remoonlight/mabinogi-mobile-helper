import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from test_map_pan_native import town


@pytest.fixture
def clock(monkeypatch):
    state=SimpleNamespace(now=0.)
    monkeypatch.setattr(maps.time,'monotonic',lambda:state.now)
    monkeypatch.setattr(maps.time,'sleep',lambda n:setattr(state,'now',state.now+n))
    monkeypatch.setattr(maps,'_map_ui_settle',lambda _: .24)
    return state


def test_after_verified_pan_transient_reads_wait_then_open_one_card(town,monkeypatch,clock):
    reader=maps._map_target_view;pan=maps._pan_map_marker;pending=[0]
    def read(*args,**kwargs):
        if pending[0]:pending[0]-=1;return None
        return reader(*args,**kwargs)
    def move(*args,**kwargs):
        result=pan(*args,**kwargs)
        if result['ok']:pending[0]=2
        return result
    monkeypatch.setattr(maps,'_map_target_view',read)
    monkeypatch.setattr(maps,'_pan_map_marker',move)
    result=town.run()
    assert result['ok'] and result['verified']
    assert len(town.drags)==1 and len(town.clicks)==1 and clock.now>=.08


def test_unready_target_expires_without_old_seek_or_new_input(town,clock):
    town.fault='missing'
    result=town.run()
    assert not result['ok'] and result['stage']=='npc_avatar_unverified'
    assert not town.drags and not town.clicks and .24<=clock.now<=.32


def test_cancel_in_read_only_town_wait_stops_without_input(town,monkeypatch,clock):
    town.fault='missing'
    def stop():
        if clock.now>=.08:raise maps.AbortRequested('cancel during native target wait')
    monkeypatch.setattr(maps,'check_abort',stop)
    result=town.run()
    assert result['stage']=='aborted' and not town.drags and not town.clicks


def test_recheck_failure_before_card_click_can_settle_without_duplicate_input(town,monkeypatch,clock):
    town.view['rectangles'][0]=[900,600,93.6,93.6]
    original=maps._click_native_town_avatar;calls=[0]
    def click(*args,**kwargs):
        calls[0]+=1
        if calls[0]==1:return {'ok':False,'stage':'npc_avatar_unverified','verified':False}
        return original(*args,**kwargs)
    monkeypatch.setattr(maps,'_click_native_town_avatar',click)
    result=town.run()
    assert result['ok'] and len(town.clicks)==1 and not town.drags and calls[0]==2


def test_user_stall_near_top_edge_has_a_bound_safe_pan_before_any_avatar_click():
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/nerys_top_edge_20261208.json').read_text('utf8'))
    win=WindowInfo(**source['window']);fact=source['pan']
    assert fact['npc_name']=='奈麗絲' and fact['npc_sheet_id']==298166348
    x,y,w,h=fact['rectangles'][0]
    assert y<0 and source['marker']['buttons']['奈麗絲']['usable']
    assert not (.08*win.width<=x+w/2<=.92*win.width and .12*win.height<=y+h/2<=.88*win.height)
    assert maps._map_pan_step(fact,win)==tuple(source['pan_step'])
