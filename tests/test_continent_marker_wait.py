from dataclasses import replace
from types import SimpleNamespace
import pytest

from mm_assist.nav import map_atlas as maps
from synthetic_map_place import declared_place
from test_continent_result_native import result_route
from test_repair_town_memory import navigation


@pytest.fixture
def clock(monkeypatch):
    state=SimpleNamespace(now=0.)
    monkeypatch.setattr(maps.time,'monotonic',lambda:state.now)
    monkeypatch.setattr(maps.time,'sleep',lambda n:setattr(state,'now',state.now+n))
    monkeypatch.setattr(maps,'_map_ui_settle',lambda _: .24)
    return state


def test_marker_population_waits_without_input_then_uses_one_verified_city_click(navigation,monkeypatch,clock):
    n=navigation;run=result_route(n,monkeypatch,after='town',ocr=False);reads=[]
    def seek(*args,**kwargs):
        reads.append(clock.now)
        return declared_place(n.world_snap,n.win) if len(reads)>=3 else None
    monkeypatch.setattr(maps,'_map_target_view',seek)
    result=run()
    assert result['ok'] and result['stage']=='continent_enter'
    assert reads[:3]==pytest.approx([0,.08,.16])
    assert len(n.state.clicks)==1 and not n.state.arrivals


def test_marker_never_ready_expires_original_settle_budget_without_click(navigation,monkeypatch,clock):
    n=navigation;run=result_route(n,monkeypatch,ocr=False)
    monkeypatch.setattr(maps,'_map_target_view',lambda *a,**k:None)
    result=run()
    assert not result['ok'] and result['stage']=='continent_atlas_miss'
    assert .24<=clock.now<=.32 and not n.state.clicks


def test_cancel_during_marker_wait_never_clicks_or_reopens(navigation,monkeypatch,clock):
    n=navigation;run=result_route(n,monkeypatch,ocr=False)
    monkeypatch.setattr(maps,'_map_target_view',lambda *a,**k:None)
    def abort():
        if clock.now>=.08:raise maps.GuardError('cancelled during marker wait')
    monkeypatch.setattr(maps,'check_abort',abort)
    with pytest.raises(maps.GuardError,match='cancelled during marker wait'):run()
    assert not n.state.clicks and clock.now==pytest.approx(.08)


def test_resource_change_during_pending_marker_is_not_treated_as_loading(navigation,monkeypatch,clock):
    n=navigation;run=result_route(n,monkeypatch,ocr=False)
    def seek(*a,**k):
        n.state.snap=replace(n.world_snap,map_view={**n.world_snap.map_view,'resource_name':'OtherWorld'})
        return None
    monkeypatch.setattr(maps,'_map_target_view',seek)
    result=run()
    assert not result['ok'] and result['error']=='当前大陆地图资源已变化'
    assert not n.state.clicks and clock.now==0


def test_different_selected_map_never_authorizes_city_click(navigation,monkeypatch,clock):
    n=navigation;run=result_route(n,monkeypatch,ocr=False)
    fact=declared_place(n.world_snap,n.win)
    fact['selected_map_view']={**fact['selected_map_view'],'geo_key':-1}
    monkeypatch.setattr(maps,'_map_target_view',lambda *a,**k:fact)
    result=run()
    assert not result['ok'] and result['stage']=='continent_atlas_miss'
    assert not n.state.clicks and .24<=clock.now<=.32
