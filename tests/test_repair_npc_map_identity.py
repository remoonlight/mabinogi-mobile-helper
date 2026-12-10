from native_geometry import fixture_sha256
from dataclasses import replace
from types import SimpleNamespace as NS
import time

import pytest

from mm_assist.config import AppConfig
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.perception.ocr import OcrLine
from mm_assist.platform.window import WindowInfo
from test_repair_town_memory import recorded


def call_npc(win, frame, lines):
    return maps._map_goto_npc_arrive(AppConfig(), win, img=frame, lines=lines,
        region='杜巴頓', npc='奈麗絲',
        level='town', timeout_s=1, idle_abort_s=1, wait_arrive=False)


@pytest.fixture
def current_town(monkeypatch):
    row, frame, snap = recorded('repair_town_20261207')
    from pathlib import Path
    fixture = Path(__file__).parent/'fixtures/map_memory/repair_town_20261207.png'
    assert fixture_sha256(fixture) == row['sha256']
    state = NS(snap=snap, reads=0, npc_calls=[])
    def read(**kw):
        state.reads += 1
        return replace(state.snap, sampled_ts=time.time())
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: NS(read=read))
    def npc(*a, **kw):
        state.npc_calls.append(kw)
        return {'ok': False, 'stage': 'npc_boundary', 'error': 'offline boundary'}
    monkeypatch.setattr(maps, 'town_pixel_click_npc', npc)
    monkeypatch.setattr(maps, '_click', lambda *a, **kw: pytest.fail('no game input'))
    return state, WindowInfo(0, 'offline', 0, 0, 1920, 1440), frame


def test_current_town_reaches_npc_boundary_without_ocr(current_town):
    state, win, frame = current_town
    result = call_npc(win, frame, [])
    assert result['stage'] == 'npc_boundary'
    assert len(state.npc_calls) == 1


@pytest.mark.parametrize('fault', ['world', 'other_town', 'unready', 'covered', 'stale', 'reused', 'identity_change'])
def test_invalid_current_map_cannot_be_overridden_by_town_ocr(current_town, monkeypatch, fault):
    state, win, frame = current_town
    base = state.snap
    if fault == 'world':
        base = replace(base, map_view={**base.map_view, 'map_type': 1, 'resource_name': 'WorldMap@v2'})
    elif fault == 'other_town':
        base = replace(base, map_view={**base.map_view, 'resource_name': 'Bankor', 'titles': {'town': '班克爾'}})
    elif fault == 'unready':
        base = replace(base, ready=False)
    elif fault == 'covered':
        base = replace(base, names=[*base.names, 'UnknownPopup'])
    elif fault == 'reused':
        base = replace(base, error='stack_read_reused')
    def read(**kw):
        state.reads += 1
        return replace(base, sampled_ts=time.time()-(10 if fault == 'stale' else 0),
            map_identity=(1, 2, 3) if fault == 'identity_change' and state.reads%2 == 0 else base.map_identity)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: NS(read=read))
    result = call_npc(win, frame, [OcrLine(text='杜巴頓', confidence=1, box=None)])
    assert not result['ok'] and result['stage'] == 'region'
    assert state.npc_calls == []
