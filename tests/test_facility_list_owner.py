import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.memory.readers import facility_ui, ui_stack


@pytest.fixture
def list_memory(monkeypatch):
    source = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/facility_parent_kind_20261210.json').read_bytes())
    data = {}
    for row in source['snapshot_checked'][0]:
        for i, value in enumerate(bytes.fromhex(row['hex'])):
            address = row['address'] + i
            assert address not in data or data[address] == value
            data[address] = value

    def read(handle, address, size):
        try:
            return bytes(data[address + i] for i in range(size))
        except KeyError:
            return None

    def write(address, value):
        for i, byte in enumerate(value):
            data[address + i] = byte

    monkeypatch.setattr(facility_ui, 'read_mem', read)
    resolved = {r['rva']: r['klass'] for r in source['resolved']}
    api = next(r['rva'] for r in source['resolved'] if r['rva'] != int(facility_ui._config()['semantic_model']['typeinfo_rva'], 0))
    monkeypatch.setattr(facility_ui, 'resolve_klass', lambda h, ga, rva: resolved[rva])
    title = source['renders'][0]['title_pointer']
    attribute = source['renders'][0]['title_field']
    descriptor = struct.pack('<iBBHi', attribute['name_id'], attribute['type'], attribute['aux_high'], attribute['aux_low'], attribute['i32'])
    addresses = {r['address'] + bytes.fromhex(r['hex']).index(descriptor) for r in source['snapshot_checked'][0] if descriptor in bytes.fromhex(r['hex'])}
    field, = addresses
    from mm_assist.memory.readers.living_skill_ui import _Objects
    from mm_assist.memory.process import MemorySnapshot
    o = _Objects(MemorySnapshot(1, deadline=float('inf'), reader=read))
    objects = o.link(source['renders'][0]['render']['view_root'][0], 'xvalueObjects')
    off = {k: int(v, 0) for k, v in facility_ui._config()['offsets'].items()}
    keys, values = [o.ptr(objects + off[k]) for k in ['Dict.keys', 'Dict.values']]
    return SimpleNamespace(source=source, data=data, read=read, write=write, title=title, field=field,
                           objects=objects, keys=keys, values=values, off=off,
                           observe=lambda: facility_ui.read_active_facility(1, 1, api, budget_s=2))


def test_current_list_uses_bound_wood_title_when_instance_kind_is_stale(list_memory):
    m = list_memory
    assert m.source['same_scene'] and m.source['validations'] == [True]
    assert m.source['renders'][0]['facility_type'] == 4
    assert m.source['renders'][0]['bound_title'] == '木材加工'
    fact = m.observe()
    assert fact is not None and fact['facility'] == 'wood'
    assert '高級木材' in fact['named_buttons']
    assert fact['buttons']['claim_all']['usable'] is True


@pytest.mark.parametrize('fault', ['missing', 'unknown', 'wrong_registered', 'type', 'aux_high', 'aux_low', 'changed',
                                  'count_zero', 'count_large', 'short_keys', 'duplicate_keys', 'other_root'])
def test_stale_instance_never_bypasses_missing_or_changed_title_binding(list_memory, monkeypatch, fault):
    m = list_memory
    if fault == 'missing':
        del m.data[m.title + 0x14]
    elif fault in {'type', 'aux_high', 'aux_low'}:
        m.data[m.field + {'type': 4, 'aux_high': 5, 'aux_low': 6}[fault]] = 7 if fault == 'type' else 1
    elif fault in {'count_zero', 'count_large'}:
        m.write(m.objects + m.off['Dict.count'], struct.pack('<I', 0 if fault == 'count_zero' else 4097))
    elif fault == 'short_keys':
        m.write(m.keys + m.off['Array.length'], struct.pack('<I', 0))
    elif fault == 'duplicate_keys':
        m.write(m.keys + m.off['Array.data'] + 8, m.read(1, m.keys + m.off['Array.data'], 8))
    elif fault == 'other_root':
        count = struct.unpack('<I', m.read(1, m.objects + m.off['Dict.count'], 4))[0]
        for i in range(count):
            address = m.keys + m.off['Array.data'] + i * 8
            key, name = struct.unpack('<II', m.read(1, address, 8))
            if key == m.source['renders'][0]['render']['view_root'][1] and name == m.source['renders'][0]['title_field']['name_id']:
                m.write(address, struct.pack('<II', key + 100000, name))
    elif fault == 'changed':
        seen = [0]

        def changing(handle, address, size):
            raw = m.read(handle, address, size)
            if raw is not None and address <= m.title + 0x14 < address + size:
                seen[0] += 1
                if seen[0] > 1:
                    raw = bytearray(raw)
                    raw[m.title + 0x14 - address] ^= 1
                    return bytes(raw)
            return raw

        monkeypatch.setattr(facility_ui, 'read_mem', changing)
    else:
        m.write(m.title + 0x14, ('未知加工' if fault == 'unknown' else '金屬加工').encode('utf-16-le'))
    assert m.observe() is None


def test_correct_instance_kind_preserves_original_list_result(list_memory):
    m = list_memory
    from mm_assist.memory.readers.living_skill_ui import _Objects
    from mm_assist.memory.process import MemorySnapshot
    o = _Objects(MemorySnapshot(1, deadline=float('inf'), reader=m.read))
    api = next(r['klass'] for r in m.source['resolved'] if r['rva'] != int(facility_ui._config()['semantic_model']['typeinfo_rva'], 0))
    off = {k: int(v, 0) for k, v in facility_ui._config()['offsets'].items()}
    stacking = o.ptr(o.ptr(api + off['klass.static_fields']) + off['UIAPI.Stacking'])
    players = o.ptr(stacking + off['Stacking.players'])
    count = struct.unpack('<I', m.read(1, players + off['MMList.size'], 4))[0]
    instances = [o.ptr(o.ptr(o.ptr(players + off['MMList.items']) + off['Array.data'] + i * 8) + off['Player.instance']) for i in range(count)]
    instance, = [p for p in instances if m.read(1, o.ptr(o.ptr(p) + off['klass.name']), 128).split(b'\0', 1)[0] == b'AlteringFacilityPopupUIInstance']
    m.write(instance + off['Facility.type'], struct.pack('<I', 1))
    expected = facility_ui.select_facility_view(m.source['renders'][0]['render'], 1)
    fact = m.observe()
    assert {k: v for k, v in fact.items() if k != 'identity'} == expected


def test_bound_list_reaches_native_navigation_without_pixels(list_memory, monkeypatch):
    from mm_assist.life_execute.ui_logic import resolve_navigation
    m = list_memory
    identity = m.source['before']['process_identity']
    fact = m.observe()
    assert fact is not None
    fact.update(game_pid=identity['pid'], process_identity=identity)

    def forbidden(*args, **kwargs):
        pytest.fail('list ownership requested image matching')

    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    reader = SimpleNamespace(_h=1, read=lambda **kw: ui_stack.UiStackSnap(names=m.source['before']['names'], ready=True, sampled_ts=time.time(), process_identity=identity), read_mmml_ui=lambda *args: None, read_facility_ui=lambda: fact)
    where = resolve_navigation(native_only=True, client_size=(1920, 1440), reader=reader)
    assert where.node == 'facility:wood' and where.source == 'direct+mem'
