import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui, mmml_windows, overlay_ui, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo

SOURCE = Path(__file__).parent/'fixtures/mmml_controls/stella_recommend_20261208.json'


@pytest.fixture
def model(monkeypatch):
    source = json.loads(SOURCE.read_text(encoding='utf8'))
    data = {row['address']+i: value for row in source['checked_fields']
            for i, value in enumerate(bytes.fromhex(row['hex']))}
    m = NS(source=source, data=data, animate=None, sequence=0)
    def read(handle, address, size):
        m.sequence += 1
        if m.animate is not None:
            put(m.animate, '<f', 1400+m.sequence*.001)
        try:return bytes(data[a] for a in range(address, address+size))
        except KeyError:return None
    def put(address, fmt, *values):
        data.update({address+i: value for i, value in enumerate(struct.pack(fmt, *values))})
    o = _Objects(process.MemorySnapshot(1, reader=read, deadline=float('inf')))
    m.read, m.put, m.o = read, put, o
    m.instance = source['instances'][overlay_ui.INSTANCE]
    m.control = source['view']['buttons']['關閉']['control']
    m.button = source['view']['buttons']['關閉']['element']
    m.state = source['states'][0]['address']
    m.controller = source['children']['controller']['address']
    def attribute_address(row):
        packed = struct.pack('<iBBHi', row['name_id'], row['type'], row['aux_high'], row['aux_low'], row['i32'])
        found = {r['address']+index for r in source['checked_fields']
                 if (index := bytes.fromhex(r['hex']).find(packed)) >= 0}
        assert len(found) == 1
        return found.pop()
    m.close_event_address = attribute_address(next(a for a in source['ui_data_attributes'] if a['name'] == 'onClose'))
    m.data_reference_address = attribute_address(source['view']['render']['root_attributes'][0])
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(overlay_ui, 'resolve_klass', lambda *a: source['uiapi_class'])
    monkeypatch.setattr(mmml_windows, 'resolve_klass', lambda h, ga, rva:
                        source['uiapi_class'] if rva == source['rvas']['UIAPI'] else source['name_table_class'])
    monkeypatch.setattr(facility_ui, 'resolve_klass', lambda *a: source['name_table_class'])
    monkeypatch.setattr(ui_stack, 'resolve_klass', lambda *a: source['presentation_class'])
    return m


def read_model(m, size=(1920, 1440), diagnostics=None):
    return overlay_ui.read_overlay(1, m.source['before']['process_identity']['module_base'],
        m.source['rvas']['UIAPI'], *size, presentation_rva=m.source['rvas']['PresentationSingleton'],
        budget_s=3, diagnostics=diagnostics)


def install_reader(m, monkeypatch):
    identity = m.source['before']['process_identity']
    reader = ui_stack.Il2CppUiStackReader()
    reader._h, reader._pid, reader._ga = 1, identity['pid'], identity['module_base']
    monkeypatch.setattr(ui_stack, 'read_identity', lambda *a: copy.deepcopy(identity))
    monkeypatch.setattr(ui_stack, 'find_game_pid', lambda: identity['pid'])
    def snap(**kwargs):
        return ui_stack.UiStackSnap(names=m.source['before']['names'][:], ready=True,
            sampled_ts=time.time(), process_identity=copy.deepcopy(identity))
    monkeypatch.setattr(reader, 'read', snap)
    return reader


def test_recorded_visible_overlay_geometry_remains_disabled(model):
    m = model
    assert m.source['snapshot_valid'] and m.source['same_process'] and m.source['window_visibility'][0]['visible']
    fact = read_model(m)
    assert fact['profile'] == 'overlay' and fact['owner_kind'] == 'stella_recommend' and fact['present']
    assert fact['buttons']['關閉']['rect'] == pytest.approx([1519.9990234375, 16, 64, 64])
    assert fact['buttons']['關閉']['usable'] is False
    assert m.source['can_execute_field'] == '0100'
    assert m.source['owner_binding']['controller_contest'] != m.source['owner_binding']['state_contest']


@pytest.mark.parametrize('size,expected', [((1920, 1440), (1862, 58)), ((1280, 960), (1242, 38))])
def test_declared_enabled_control_uses_captured_geometry_without_image(model, monkeypatch, size, expected):
    m = model
    m.put(m.o.field(m.control, 'canExecuteNullable'), '<BB', 1, 1)
    fact = read_model(m, size)
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('native overlay requested image matching'))
    assert ui_nav.locate_edge({'id': 'overlay_x_main_hud'}, None,
        memory_view=fact, client_size=size) == expected


@pytest.mark.parametrize('fault', ['state', 'player', 'model', 'recommendations', 'template', 'event', 'flag'])
def test_rebound_owner_or_close_event_cannot_publish_geometry(model, fault):
    m = model
    if fault == 'state': m.put(_inherited_field(m.o, m.instance, '<UIState>k__BackingField'), '<Q', m.instance)
    elif fault == 'player': m.put(_inherited_field(m.o, m.instance, 'player'), '<Q', m.controller)
    elif fault == 'model': m.put(m.o.field(m.controller, 'viewModel'), '<Q', m.controller)
    elif fault == 'recommendations': m.put(m.o.field(m.state, 'Recommendations'), '<Q', 0)
    elif fault == 'template':
        string = m.o.ptr(_inherited_field(m.o, m.instance, 'strTemplateName'))
        m.put(string+0x14, '<H', ord('X'))
    elif fault == 'event': m.put(m.o.field(m.controller, 'name_close'), '<i', 1)
    else: m.put(m.o.field(m.state, 'IsOpenStellagramMainUIOnClose'), '<B', 1)
    assert read_model(m) is None


def test_close_that_opens_stellagram_is_not_authorized_for_hud_return(model):
    m = model
    m.put(m.o.field(m.control, 'canExecuteNullable'), '<BB', 1, 1)
    m.put(m.o.field(m.state, 'IsOpenStellagramMainUIOnClose'), '<B', 1)
    m.put(m.o.field(m.instance, 'isOpenStellagramMainUIOnClose'), '<B', 1)
    fact = read_model(m)
    assert fact['opens_main_on_close'] and not fact['buttons']['關閉']['usable']


def test_unrelated_animation_is_outside_the_close_chain(model):
    m = model
    offset = int(facility_ui._config()['offsets']['Element.layout'], 0)
    m.animate = 1988837361920+offset
    fact = read_model(m)
    assert fact['buttons']['關閉']['rect'] == pytest.approx([1519.9990234375, 16, 64, 64])


def test_changed_close_geometry_invalidates_the_snapshot(model):
    m = model
    m.animate = m.button+int(facility_ui._config()['offsets']['Element.layout'], 0)
    diagnostics = {}
    assert read_model(m, diagnostics=diagnostics) is None
    assert 'changed:' in diagnostics['error']


@pytest.mark.parametrize('size', [(0, 1440), (True, 1440), (1920, 1080)])
def test_invalid_or_mismatched_client_never_gets_close_geometry(model, size):
    assert read_model(model, size) is None


def test_visibility_unknown_is_not_interpreted_as_a_closed_window(model, monkeypatch):
    monkeypatch.setattr(overlay_ui, 'read_mmml_windows', lambda *a, **k: None)
    assert read_model(model) is None


@pytest.mark.parametrize('fault', ['reference', 'event_type'])
def test_root_data_path_must_reach_the_owned_close_event(model, fault):
    if fault == 'reference': model.put(model.data_reference_address+8, '<i', -1)
    else: model.put(model.close_event_address+4, '<B', 7)
    assert read_model(model) is None


def test_invisible_root_keeps_close_unusable(model, monkeypatch):
    window = {**model.source['window_visibility'][0], 'visible': False}
    monkeypatch.setattr(overlay_ui, 'read_mmml_windows', lambda *a, **k: {'windows': [window]})
    model.put(model.o.field(model.control, 'canExecuteNullable'), '<BB', 1, 1)
    fact = read_model(model)
    assert fact['present'] is False and fact['buttons']['關閉']['usable'] is False


def test_unknown_covering_state_cannot_supply_overlay_geometry(model, monkeypatch):
    original = ui_stack._read_current_state_stacks
    def covered(*args, **kwargs):
        stacks, names, category, states = original(*args, **kwargs)
        return stacks, names+['UnknownPopupUIState'], category, states
    monkeypatch.setattr(ui_stack, '_read_current_state_stacks', covered)
    assert read_model(model) is None


def test_formal_resolver_and_status_observer_publish_current_native_overlay(model, monkeypatch):
    m = model
    reader = install_reader(m, monkeypatch)
    where = ui_logic.resolve_navigation(None, reader=reader, native_only=True, client_size=(1920, 1440))
    assert where.node == 'overlay' and where.mmml_view['profile'] == 'overlay'
    assert where.mmml_view['buttons']['關閉']['usable'] is False
    monitor = SceneMonitor(load_config())
    monitor._stack_reader, monitor._last_win = reader, WindowInfo(0, 'declared', 0, 0, 1920, 1440)
    result = monitor._stack_snap()
    assert result.mmml_view['profile'] == 'overlay' and result.mmml_view['identity'] == where.mmml_view['identity']
    reader._h = None


def test_pending_registered_overlay_cannot_fall_back_to_visual_closing(model, monkeypatch):
    reader = install_reader(model, monkeypatch)
    monkeypatch.setattr(reader, 'read_overlay_ui', lambda *a, **k: None)
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('pending overlay requested image matching'))
    frame = np.full((1440, 1920, 3), 30, np.uint8)
    where = ui_logic.resolve_navigation(frame, reader=reader)
    assert where.node == 'unknown' and where.mmml_view is None
    reader._h = None


def test_common_popup_keeps_priority_over_the_recommendation_layer(model, monkeypatch):
    m = model
    reader = install_reader(m, monkeypatch)
    m.source['before']['names'].append('ButtonCommonPopupInstance')
    data = json.loads((SOURCE.parent.parent/'prefab_controls/network_retry_20261206.json').read_text(encoding='utf8'))
    fact = {**data['fact'], 'process_identity': m.source['before']['process_identity']}
    monkeypatch.setattr(reader, 'read_popup_ui', lambda *a, **k: copy.deepcopy(fact))
    monkeypatch.setattr(reader, 'read_overlay_ui', lambda *a, **k: pytest.fail('overlay hid the current common popup'))
    where = ui_logic.resolve_navigation(None, reader=reader, native_only=True, client_size=(1920, 1440))
    assert where.node == 'network_retry' and where.mmml_view['profile'] == 'network_retry'
    monitor = SceneMonitor(load_config())
    monitor._stack_reader, monitor._last_win = reader, WindowInfo(0, 'declared', 0, 0, 1920, 1440)
    assert monitor._stack_snap().mmml_view['profile'] == 'network_retry'
    reader._h = None


@pytest.mark.parametrize('fault', ['identity', 'owner', 'source', 'present', 'error', 'diagnostic'])
def test_invalid_explicit_overlay_fact_never_uses_an_image_fallback(model, monkeypatch, fault):
    fact = read_model(model)
    if fault == 'identity': fact['identity'] = []
    elif fault == 'owner': fact['owner_kind'] = 'other'
    elif fault == 'source': fact['src'] = 'other'
    elif fault == 'present': fact['present'] = False
    elif fault == 'error': fact['error'] = 'changed'
    else: fact['diagnostic_only'] = True
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('invalid overlay requested image matching'))
    assert ui_nav.locate_edge({'id': 'overlay_x_main_hud'}, None,
        memory_view=fact, client_size=(1920, 1440)) is None
