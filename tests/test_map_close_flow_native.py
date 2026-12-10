import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.config import AppConfig
from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory.readers import inventory_ui, ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from test_map_close_native import model, install_reader


@pytest.fixture
def scene(model, monkeypatch):
    reader = install_reader(model, monkeypatch)
    original_read, original_resolve = reader.read, ui_logic.resolve_navigation
    s = NS(win=WindowInfo(0, 'declared', 0, 0, 1920, 1440), page='map',
           clicks=[], sleeps=[], views=[], close_on=1, refused=False, abort_at=0, guards=0)
    identity = original_read().process_identity
    def read(**kwargs):
        return original_read(**kwargs) if s.page == 'map' else ui_stack.UiStackSnap(
            names=['HudUIStepState'] if s.page == 'hud' else ['UnknownPopupUIState'],
            ready=True, sampled_ts=time.time(), process_identity=identity)
    def resolve(*args, **kwargs):
        result = original_resolve(*args, **kwargs)
        s.views.append((kwargs, result))
        return result
    def click(win, x, y):
        s.clicks.append((win, x, y))
        if len(s.clicks) == s.close_on:
            s.page = 'hud'
        return not s.refused
    def guard():
        s.guards += 1
        if s.abort_at == s.guards:
            raise maps.AbortRequested('manual pause')
    def forbidden(*args, **kwargs):
        pytest.fail('native close flow used a screenshot, OCR, image or calibrated coordinate')
    monkeypatch.setattr(reader, 'read', read)
    monkeypatch.setattr(reader, 'read_hud_ui', lambda *a: None)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    monkeypatch.setattr(ui_logic, 'resolve_navigation', resolve)
    monkeypatch.setattr(maps, 'refresh_window', lambda win: s.win)
    monkeypatch.setattr(maps, '_click', click)
    monkeypatch.setattr(maps, 'check_abort', guard)
    monkeypatch.setattr(maps.time, 'sleep', s.sleeps.append)
    for name in ('snap', '_grab_map_frame'):
        monkeypatch.setattr(maps, name, forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    monkeypatch.setattr(ui_nav, '_match', forbidden)
    return s


def test_native_owned_close_click_and_independent_post_read(scene):
    s = scene
    assert maps.ensure_map_closed(AppConfig(), s.win, rounds=4) == s.win
    assert s.clicks == [(s.win, 1876, 40)] and s.sleeps == [.35]
    assert len(s.views) == 2 and s.views[0][1].mmml_view['profile'] == 'map_controls'
    assert s.views[1][1].node not in {'map', 'map_continent', 'map_dunbarton'}
    assert all(kw == {'native_only': True, 'client_size': (1920, 1440)} for kw, _ in s.views)


@pytest.mark.parametrize('fault', ['hud', 'unknown', 'covered', 'stale', 'process', 'disabled', 'missing', 'changed'])
def test_no_close_without_current_owned_geometry(scene, model, monkeypatch, fault):
    s = scene
    if fault in {'hud', 'unknown'}:
        s.page = fault
    elif fault in {'covered', 'stale', 'process'}:
        reader = install_reader(model, monkeypatch, fault)
        monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    elif fault == 'disabled':
        model.m.put(model.control_fields['enabled'], '<B', 0)
    elif fault == 'missing':
        model.geometry_missing = True
    else:
        model.geometry_changed = True
    assert maps.ensure_map_closed(AppConfig(), s.win, rounds=3) == s.win
    assert s.clicks == [] and s.sleeps == []


@pytest.mark.parametrize('rounds', [0, 1, 3])
def test_round_budget_requires_fresh_paired_native_facts(scene, rounds):
    s = scene
    s.close_on = 99
    maps.ensure_map_closed(AppConfig(), s.win, rounds=rounds)
    count = max(1, rounds)
    assert len(s.clicks) == count and len(s.views) == count + 1
    assert s.sleeps == [.35] * count
    assert all(row[1:] == (1876, 40) for row in s.clicks)


def test_input_refusal_returns_without_wait_or_repeating(scene):
    s = scene
    s.refused = True
    maps.ensure_map_closed(AppConfig(), s.win, rounds=3)
    assert len(s.clicks) == len(s.views) == 1 and s.sleeps == []


@pytest.mark.parametrize('abort_at, emitted', [(1, 0), (2, 0), (3, 1)])
def test_manual_abort_preserves_emitted_input_budget(scene, abort_at, emitted):
    s = scene
    s.close_on, s.abort_at = 99, abort_at
    with pytest.raises(maps.AbortRequested, match='manual pause'):
        maps.ensure_map_closed(AppConfig(), s.win, rounds=3)
    assert len(s.clicks) == emitted and s.sleeps == [.35] * emitted


def test_each_round_uses_refreshed_client_and_its_native_geometry(scene, monkeypatch):
    s = scene
    s.close_on = 2
    monkeypatch.setattr(inventory_ui, 'overlay_rect', lambda *a, **kw: [s.win.width - 64, 20, 40, 40])
    def resize(seconds):
        s.sleeps.append(seconds)
        s.win = WindowInfo(0, 'declared', 0, 0, 1280, 960)
    monkeypatch.setattr(maps.time, 'sleep', resize)
    result = maps.ensure_map_closed(AppConfig(), s.win, rounds=3)
    assert result == s.win and result.width == 1280
    assert [row[1:] for row in s.clicks] == [(1876, 40), (1236, 40)]
    assert [kw['client_size'] for kw, _ in s.views] == [(1920, 1440), (1280, 960), (1280, 960)]
