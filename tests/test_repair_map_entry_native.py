import time
from dataclasses import replace

import pytest

from mm_assist.nav import map_atlas as maps
from mm_assist.perception.ocr import OcrLine
from test_repair_town_memory import navigation, goto


def town_lines():
    return [OcrLine('歐拉大陸／杜巴頓', .99, [[80, 30], [360, 30], [360, 60], [80, 60]]),
            OcrLine('鐵匠鋪旅館銀行', .99, [[400, 200], [650, 200], [650, 230], [400, 230]])]


def prepare(n, monkeypatch, lean, lines):
    monkeypatch.setattr('mm_assist.nav.compat.in_production_mode', lambda: lean)
    monkeypatch.setattr('mm_assist.nav.compat.prefer_visible_clicks', lambda: False)
    opens = []
    def opened(*a, **kw):
        opens.append(kw)
        return maps.MapSnapshot(state='map', lines=lines, blob=maps._blob(lines))
    monkeypatch.setattr(maps, 'open_map', opened)
    return opens


@pytest.mark.parametrize('lean', [True, False])
def test_town_route_uses_no_ocr_tier_or_header(navigation, monkeypatch, lean):
    n = navigation
    opens = prepare(n, monkeypatch, lean, [])
    result = goto(n.win)
    assert result['stage'] == 'npc_navigation_boundary'
    assert len(opens) == len(n.state.arrivals) == 1
    assert n.state.arrivals[0]['level'] == 'town'
    assert opens[0]['skip_precheck'] is lean


@pytest.mark.parametrize('lean,fault', [
    (lean,fault) for lean in (True,False) for fault in ('stale','unready','covered','identity_change',
        'resource_change','wrong_resource','wrong_title','wrong_type','reused')
    if lean or fault=='stale'
])
def test_town_text_cannot_replace_invalid_native_map(navigation, monkeypatch, lean, fault):
    n = navigation
    prepare(n, monkeypatch, lean, town_lines())
    from mm_assist.memory.readers import ui_stack
    base = n.town_snap
    fact = dict(base.map_view)
    if fault == 'wrong_resource': fact['resource_name'] = 'Bankor'
    if fault == 'wrong_title': fact['titles'] = {'town': '班克爾'}
    if fault == 'wrong_type': fact['map_type'] = 1
    base = replace(base, map_view=fact, ready=fault != 'unready',
        names=base.names + (['UnknownPopup'] if fault == 'covered' else []),
        error='stack_read_reused' if fault == 'reused' else '')
    calls = []
    def read(**kw):
        calls.append(1)
        return replace(base, sampled_ts=time.time()-(10 if fault == 'stale' else 0),
            map_identity=(1, 2, 3) if fault == 'identity_change' and len(calls) % 2 == 0 else base.map_identity,
            map_view={**fact, 'resource_name': 'Bankor'}
                if fault == 'resource_change' and len(calls) % 2 == 0 else fact)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: type('Reader', (), {'read': staticmethod(read)})())
    monkeypatch.setattr(maps, 'continent_pixel_enter_dubarton', lambda *a, **kw:
        {'ok': False, 'stage': 'declared_continent_boundary', 'error': 'not town'})
    result = goto(n.win)
    assert not result['ok'] and n.state.arrivals == [] and n.state.clicks == []


@pytest.mark.parametrize('lean,after', [
    (lean,after) for lean in (True,False) for after in ('town','world','other_town','unknown')
    if lean or after in ('town','unknown')
])
def test_city_entry_rechecks_native_map_without_ocr(navigation, monkeypatch, lean, after):
    n = navigation
    n.state.snap, n.state.frame = n.world_snap, n.world
    prepare(n, monkeypatch, lean, town_lines())
    entries = []
    def enter(*a, **kw):
        entries.append(kw)
        n.state.frame = n.town
        n.state.snap = {'town': n.town_snap, 'world': n.world_snap,
            'other_town': replace(n.town_snap, map_view={**n.town_snap.map_view,
                'resource_name': 'Bankor', 'titles': {'town': '班克爾'}}),
            'unknown': replace(n.town_snap, ready=False)}[after]
        return {'ok': True, 'win': n.win, 'stage': 'declared_city_entry'}
    monkeypatch.setattr(maps, 'continent_pixel_enter_dubarton', enter)
    monkeypatch.setattr(maps, 'snap', lambda *a, **kw: pytest.fail('town recheck needs no OCR'))
    result = goto(n.win)
    assert len(entries) == 1
    assert bool(n.state.arrivals) is (after == 'town')
    if after == 'town':
        assert result['stage'] == 'npc_navigation_boundary'
        assert n.state.arrivals[0]['level'] == 'town'
        assert n.state.arrivals[0]['lines'] == []
    else:
        assert not result['ok'] and result['stage'] == 'continent_enter'


@pytest.mark.parametrize('lean', [True, False])
def test_open_retry_retains_native_readiness_gate(navigation, monkeypatch, lean):
    n = navigation
    opens = prepare(n, monkeypatch, lean, town_lines())
    reads = []
    def parameters(*a):
        reads.append(1)
        return 'map_dunbarton' if len(reads) > 1 else None
    monkeypatch.setattr(maps, '_current_map_parameters', parameters)
    result = goto(n.win)
    assert len(opens) == (1 if lean else 2)
    assert bool(n.state.arrivals) is not lean
    assert (result['stage'] == 'open') is lean
