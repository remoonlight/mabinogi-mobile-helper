from dataclasses import replace

import pytest

from mm_assist.config import AppConfig
from mm_assist.nav import map_atlas as maps
from test_repair_map_entry_native import town_lines
from test_repair_town_memory import navigation
from synthetic_map_place import declared_place


def result_route(n, monkeypatch, *, localized=True, after='town', ocr=True, castle=False):
    n.state.snap, n.state.frame = n.world_snap, n.world
    target = n.town_snap
    if after == 'world': target = n.world_snap
    if after == 'other_town': target = replace(target, map_view={**target.map_view,
        'resource_name': 'Bankor', 'titles': {'town': '班克爾'}})
    if after == 'wrong_resource': target = replace(target, map_view={**target.map_view, 'resource_name': 'Bankor'})
    if after == 'wrong_title': target = replace(target, map_view={**target.map_view, 'titles': {'town': '班克爾'}})
    if after == 'wrong_type': target = replace(target, map_view={**target.map_view, 'map_type': 1})
    if after == 'unready': target = replace(target, ready=False)
    if after == 'covered': target = replace(target, names=target.names+['UnknownPopup'])
    if after == 'reused': target = replace(target, error='stack_read_reused')
    if after == 'other_world': target = replace(n.world_snap, map_view={**n.world_snap.map_view,
        'resource_name': 'WorldMap@v2'})
    def advance():
        n.state.snap, n.state.frame = target, n.town
    def seek(*a,**kw):
        if not localized:advance();return None
        return declared_place(n.world_snap,n.win) if not n.state.clicks or castle else None
    def click(*a, **kw):
        n.state.clicks.append(a[1:])
        advance()
    monkeypatch.setattr(maps, '_map_target_view', seek)
    monkeypatch.setattr(maps, '_click_norm', click)
    monkeypatch.setattr(maps, 'snap', lambda *a, **kw:
        (n.win, n.state.frame, town_lines() if ocr else [], None))
    return lambda: maps.continent_pixel_enter_dubarton(AppConfig(), n.win, lines=[], img=n.world)


@pytest.mark.parametrize('localized,after', [
    (localized,after) for localized in (True,False)
    for after in ('town','world','other_town','wrong_resource','wrong_title','wrong_type','unready','covered','reused')
    if localized or after in ('town','unready')
])
@pytest.mark.independent_dimensions('完整故障取已定位路线；未定位路线保留成功与未就绪，分别核不点击及其独有返回阶段')
def test_city_result_needs_native_town_despite_town_ocr(navigation, monkeypatch, localized, after):
    n = navigation
    run = result_route(n, monkeypatch, localized=localized, after=after)
    out = run()
    assert out['ok'] is (after == 'town')
    assert len(n.state.clicks) == int(localized)
    assert out['stage'] == ('continent_enter' if localized else 'already_town'
        if after == 'town' else 'continent_atlas_miss')
    assert n.state.arrivals == []


@pytest.mark.parametrize('localized', [True, False])
def test_town_result_reads_no_ocr(navigation, monkeypatch, localized):
    run = result_route(navigation, monkeypatch, localized=localized)
    monkeypatch.setattr(maps, 'snap', lambda *a, **kw: pytest.fail('city result must read native map facts'))
    out = run()
    assert out['ok'] and out['level'] == 'town'


def test_changed_world_resource_never_authorizes_second_castle_click(navigation, monkeypatch):
    n = navigation
    run = result_route(n, monkeypatch, after='other_world', ocr=False, castle=True)
    out = run()
    assert not out['ok'] and len(n.state.clicks) == 1


def test_same_world_keeps_existing_castle_retry_then_verifies_town(navigation, monkeypatch):
    n = navigation
    run = result_route(n, monkeypatch, after='world', ocr=False, castle=True)
    original = maps._click_norm
    def click(*a, **kw):
        original(*a, **kw)
        if len(n.state.clicks) == 2:
            n.state.snap, n.state.frame = n.town_snap, n.town
    monkeypatch.setattr(maps, '_click_norm', click)
    out = run()
    assert out['ok'] and out['level'] == 'town' and len(n.state.clicks) == 2
