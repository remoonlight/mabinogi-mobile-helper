import time
from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mm_assist.config import AppConfig
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from test_repair_town_memory import navigation


@pytest.fixture
def stage(navigation, monkeypatch):
    n = navigation
    clock = [0.]
    monkeypatch.setattr(maps.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(maps.time, 'sleep', lambda dt: clock.__setitem__(0, clock[0]+dt))
    monkeypatch.setattr(maps, '_map_ui_settle', lambda key: .2)
    monkeypatch.setattr('mm_assist.nav.compat.check_abort', lambda: None)
    def forbidden(*a, **kw):
        pytest.fail('map stage cannot consume OCR or canvas identity')
    monkeypatch.setattr(maps,'snap',forbidden)
    atlas = []
    monkeypatch.setattr(maps, '_map_target_view', lambda *a,**kw: atlas.append(1) or None)
    generic = replace(n.town_snap, map_view={**n.town_snap.map_view,
        'resource_name': 'DeclaredRegionA', 'titles': {'town': '声明地区A'}})
    other = replace(generic, map_view={**generic.map_view,
        'resource_name': 'DeclaredRegionB', 'titles': {'town': '声明地区B'}})
    third = replace(generic, map_view={**generic.map_view,
        'resource_name': 'DeclaredRegionC', 'titles': {'town': '声明地区C'}})
    pages = []
    def click(win, x, y, **kw):
        n.state.clicks.append((x, y))
        if len(pages) > 1: pages.pop(0)
        n.state.snap = pages[0]
    monkeypatch.setattr(maps, '_click', click)
    def configure(sequence):
        pages[:] = sequence
        n.state.snap, n.state.frame = pages[0], n.world
    return NS(n=n, generic=generic, other=other, third=third, configure=configure, atlas=atlas, clock=clock)


@pytest.mark.parametrize('steps', [0, 1, 2])
def test_native_resource_transition_reaches_world_without_image_identity(stage, steps):
    s = stage
    s.configure(([s.generic, s.other][-steps:] if steps else []) + [s.n.world_snap])
    out = maps.continent_pixel_enter_dubarton(AppConfig(), s.n.win, lines=[], img=s.n.world)
    assert out['stage'] == 'continent_atlas_miss' and not out['ok']
    assert len(s.n.state.clicks) == steps
    assert s.atlas == [1, 1, 1, 1] and .2 <= s.clock[0] <= .28


@pytest.mark.parametrize('fault', ['stale', 'unready', 'covered', 'reused', 'identity_change', 'resource_change'])
def test_world_pixels_never_replace_invalid_native_stage(stage, monkeypatch, fault):
    s = stage
    base = s.n.world_snap
    s.configure([base])
    calls = []
    def read(**kw):
        calls.append(1)
        return replace(base, sampled_ts=time.time()-(10 if fault == 'stale' else 0),
            ready=fault != 'unready', error='stack_read_reused' if fault == 'reused' else '',
            names=base.names+(['UnknownPopup'] if fault == 'covered' else []),
            map_identity=(1, 2, 3) if fault == 'identity_change' and len(calls)%2 == 0 else base.map_identity,
            map_view=s.generic.map_view if fault == 'resource_change' and len(calls)%2 == 0 else base.map_view)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: NS(read=read))
    out = maps.continent_pixel_enter_dubarton(AppConfig(), s.n.win, lines=[], img=s.n.world)
    assert not out['ok'] and out['stage'] == 'continent_open'
    assert s.n.state.clicks == s.atlas == []


def test_unchanged_native_map_stops_after_one_ascent(stage):
    s = stage
    s.configure([s.generic])
    out = maps.continent_pixel_enter_dubarton(AppConfig(), s.n.win, lines=[], img=s.n.world)
    assert not out['ok'] and out['stage'] == 'continent_region_stuck'
    assert len(s.n.state.clicks) == 1 and s.atlas == []


def test_native_ascent_is_bounded_at_two_changed_resources(stage):
    s = stage
    s.configure([s.generic, s.other, s.third, s.n.world_snap])
    out = maps.continent_pixel_enter_dubarton(AppConfig(), s.n.win, lines=[], img=s.n.world)
    assert not out['ok'] and out['stage'] == 'continent_region_stuck'
    assert len(s.n.state.clicks) == 2 and s.atlas == []


def test_native_town_skips_ascent_and_localization(stage):
    s = stage
    s.configure([s.n.town_snap])
    out = maps.continent_pixel_enter_dubarton(AppConfig(), s.n.win, lines=[], img=s.n.world)
    assert out['ok'] and out['stage'] == 'already_town'
    assert s.n.state.clicks == s.atlas == []


@pytest.mark.parametrize('changed', [True, False])
def test_breadcrumb_effect_is_checked_by_native_resource(stage, changed):
    s = stage
    s.configure([s.generic, s.n.world_snap] if changed else [s.generic])
    win, lines, level = maps.click_ulara_and_read_map(AppConfig(), s.n.win, [])
    assert win is s.n.win and lines == []
    assert level == ('continent' if changed else 'unknown')
    assert maps.click_ulara_and_read_map.last_changed is changed
    assert len(s.n.state.clicks) == 1 and s.atlas == []
