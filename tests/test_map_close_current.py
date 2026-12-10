import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import map_ui, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects

EDGE = {'id': 'map_dunbarton_x_main_hud', 'from': 'map_dunbarton', 'to': 'main_hud'}


@pytest.fixture(params=['map_close_current_20261208.json', 'map_cloud_current_20261208.json'])
def recorded(request, monkeypatch):
    source = json.loads((Path(__file__).parent/'fixtures/prefab_controls'/request.param).read_text('utf8'))
    data = {}
    for snapshot in source['snapshots']:
        assert snapshot['valid']
        for field in snapshot['fields']:
            for i, value in enumerate(bytes.fromhex(field['hex'])):
                address = field['address']+i
                assert address not in data or data[address] == value
                data[address] = value
    def read(handle, address, size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address, fmt, *values):
        data.update({address+i: value for i, value in enumerate(struct.pack(fmt, *values))})
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(map_ui, 'resolve_klass', lambda *args: source['uiapi_class'])
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **kw: pytest.fail('map close used image'))
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **kw: pytest.fail('map close used image backend'))
    return NS(source=source, put=put, read=read)


def replay(recorded, diagnostics=None):
    row = recorded.source
    fact = row['fact']
    return map_ui.read_map_controls(1, row['ga'], row['uiapi_rva'], *fact['screen_size'],
        stacking=fact['identity'][0], map_identity=fact['map_identity'],
        offsets={k: parse_int(v) for k, v in ui_stack._cfg()['offsets'].items()},
        budget_s=3, diagnostics=diagnostics)


def test_current_map_actual_memory_replays_same_native_rectangle(recorded):
    fact = replay(recorded)
    expected = {k: v for k, v in recorded.source['fact'].items() if k not in {'game_pid', 'process_identity'}}
    assert fact == expected
    assert ui_nav.locate_edge(EDGE, None, memory_view=fact, client_size=(1920,1440)) == (1862,58)
    assert recorded.source['same_process'] and recorded.source['window_unchanged']
    assert recorded.source['stop_before'] == recorded.source['stop_after']


@pytest.mark.parametrize('native_only', [False, True])
def test_actual_map_fact_uses_memory_in_both_navigation_modes(recorded, native_only):
    assert ui_nav.locate_edge(EDGE, NS(shape=(1440,1920,3), size=1440*1920*3),
        memory_view=replay(recorded), native_only=native_only) == (1862,58)


@pytest.mark.parametrize('fault', ['disabled','not_interactable','cannot_execute'])
def test_current_control_disabled_never_becomes_image_click(recorded, fault):
    control = recorded.source['fact']['buttons']['關閉']['control']
    o = _Objects(process.MemorySnapshot(1, deadline=time.perf_counter()+3))
    if fault == 'cannot_execute':recorded.put(o.field(control, 'canExecuteNullable'), '<BB', 1, 0)
    else:recorded.put(o.field(control, 'enabled' if fault == 'disabled' else 'interactable'), '<B', 0)
    fact = replay(recorded)
    assert fact and fact['buttons']['關閉']['usable'] is False
    assert ui_nav.locate_edge(EDGE, None, memory_view=fact, client_size=(1920,1440)) is None


@pytest.mark.parametrize('fault', ['binding','destroyed','snapshot'])
def test_current_map_binding_or_unstable_read_never_authorizes_close(recorded, monkeypatch, fault):
    row = recorded.source
    o = _Objects(process.MemorySnapshot(1, deadline=time.perf_counter()+3))
    if fault == 'binding':
        control = row['fact']['buttons']['關閉']['control']
        recorded.put(o.field(control, 'uiSlot'), '<Q', row['fact']['identity'][0])
    elif fault == 'destroyed':
        offset = parse_int(ui_stack._cfg()['offsets']['UIResourceScope.isDestroyed'])
        recorded.put(row['fact']['map_identity'][2]+offset, '<B', 1)
    else:monkeypatch.setattr(process.MemorySnapshot, 'validate', lambda *a, **kw: False)
    assert replay(recorded) is None


def test_formal_navigation_pairs_current_map_title_and_close(recorded, monkeypatch):
    row = recorded.source
    identity = row['before']['process_identity']
    reader = ui_stack.Il2CppUiStackReader()
    reader._h, reader._pid, reader._ga = 1, identity['pid'], row['ga']
    monkeypatch.setattr(ui_stack, 'read_identity', lambda *args: identity)
    monkeypatch.setattr(ui_stack, 'find_game_pid', lambda: identity['pid'])
    monkeypatch.setattr(reader, '_names_from_players', lambda: ([], row['fact']['identity'][0]))
    monkeypatch.setattr(reader, '_active_map_listener', lambda *args: tuple(row['fact']['map_identity']))
    monkeypatch.setattr(reader, 'read', lambda **kwargs: ui_stack.UiStackSnap(ready=True,
        names=copy.deepcopy(row['before']['names']), map_identity=tuple(row['fact']['map_identity']),
        map_view=copy.deepcopy(row['before']['map_view']), sampled_ts=time.time(), process_identity=identity))
    try:
        where = ui_logic.resolve_navigation(reader=reader, native_only=True, client_size=(1920,1440))
        assert where.node == row['node'] and where.map_resource == row['map_resource']
        assert ui_nav.locate_edge(EDGE, None, memory_view=where.mmml_view, client_size=(1920,1440)) == (1862,58)
        assert where.map_view == ui_stack.selected_map_view(row['before']['map_view'])
        assert where.source == 'direct+mem' and where.stack_ready is True
        assert tuple(where.stack_names) == tuple(row['before']['names'])
        assert -.05 <= time.time()-where.stack_sampled_ts <= 1.5
    finally:reader._h = None


@pytest.mark.parametrize('native_only', [False, True])
@pytest.mark.parametrize('fact', [None, {}, {'profile':'hud'}, {'profile':'map_controls','src':'diagnostic'}])
def test_map_close_without_bound_native_fact_has_no_image_fallback(monkeypatch, native_only, fact):
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **kw: pytest.fail('unready map close used image'))
    assert ui_nav.locate_edge(EDGE, NS(shape=(1440,1920,3), size=1440*1920*3),
        memory_view=fact, native_only=native_only) is None
