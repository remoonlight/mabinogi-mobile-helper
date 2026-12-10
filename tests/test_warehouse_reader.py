import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.memory import process
from mm_assist.memory.evidence import ReadEvidence, bind_evidence
from mm_assist.memory.readers import consumable, system_containers
from mm_assist.memory.readers.living_skill_ui import _Objects


@pytest.fixture
def memory(monkeypatch):
    source = json.loads((Path(__file__).parent / 'fixtures/warehouse_counts_20261210.json').read_bytes())
    data = {}
    for row in source['snapshot_checked'][0]:
        for i, value in enumerate(bytes.fromhex(row['hex'])):
            address = row['address'] + i
            assert address not in data or data[address] == value
            data[address] = value

    def read(h, address, size):
        try:
            return bytes(data[address + i] for i in range(size))
        except KeyError:
            return None

    def write(address, fmt, value):
        for i, byte in enumerate(struct.pack(fmt, value)):
            data[address + i] = byte

    monkeypatch.setattr(consumable, 'read_mem', read)
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(consumable, '_cfg', lambda: source['config'])
    monkeypatch.setattr(consumable, 'module_base', lambda *a: source['before']['module_base'])
    resolved = {r['rva']: r['klass'] for r in source['resolved']}
    monkeypatch.setattr(system_containers, 'resolve_klass', lambda h, ga, rva: resolved[rva])
    snapshot = process.MemorySnapshot(1, reader=read, deadline=time.perf_counter() + 3)
    o = _Objects(snapshot)
    _, components, _ = system_containers.current_components(snapshot, 1, next(iter(resolved)), ('ConsumableInventoryComponent',))
    comp = components['ConsumableInventoryComponent']
    off = {k: int(v, 0) for k, v in source['config']['offsets'].items()}
    account = o.ptr(comp + off['ConsumableInventoryComponent.ConsumableStacksInAccountStorage'])
    character = o.ptr(comp + off['ConsumableInventoryComponent.ConsumableStacksInCharacterStorage'])
    values = o.ptr(account + off['MMDictionary.values'])
    stack = o.ptr(values + 0x20)
    return SimpleNamespace(source=source, data=data, read=read, write=write, o=o, comp=comp, off=off,
                           account=account, character=character, values=values, stack=stack,
                           observe=lambda: consumable.read_storage_counts(1, source['before']['pid']))


def test_actual_captured_account_and_character_stock(memory):
    m = memory
    assert m.source['validations'] == [True] and m.source['before'] == m.source['after']
    assert m.observe() == m.source['storage']
    assert m.observe()['account']['魔力藥草'] == 1574 and m.observe()['character'] == {}


def test_verified_empty_warehouses_are_zero_not_unknown(memory):
    m = memory
    m.write(m.account + m.off['MMDictionary.count'], '<i', 0)
    assert m.observe() == {'account': {}, 'character': {}}


def test_nonempty_character_storage_adds_its_own_stack_without_double_count(memory):
    m = memory
    array, stack = 0x9900000000, 0x9900001000
    m.write(m.character + m.off['MMDictionary.count'], '<i', 1)
    m.write(m.character + m.off['MMDictionary.values'], '<Q', array)
    m.write(array + 0x18, '<i', 1)
    m.write(array + 0x20, '<Q', stack)
    m.write(stack, '<Q', m.o.ptr(m.stack))
    m.write(stack + m.off['ConsumableStack.SheetData'], '<Q', m.o.ptr(m.stack + m.off['ConsumableStack.SheetData']))
    m.write(stack + m.off['ConsumableStack.Count'], '<q', 6)
    result = m.observe()
    assert result['account'] == m.source['storage']['account']
    assert result['character'] == {'裂葉幼苗': 6}


@pytest.mark.parametrize('fault', ['missing', 'negative_count', 'large_count', 'short_values', 'negative_stack',
                                  'alias_bag', 'alias_storages', 'duplicate_stack', 'changed'])
def test_unreadable_changed_or_aliased_storage_is_unknown(memory, monkeypatch, fault):
    m = memory
    count_address = m.stack + m.off['ConsumableStack.Count']
    if fault == 'missing':
        del m.data[count_address]
    elif fault in {'negative_count', 'large_count'}:
        m.write(m.account + m.off['MMDictionary.count'], '<i', -1 if fault == 'negative_count' else 4097)
    elif fault == 'short_values':
        m.write(m.values + 0x18, '<i', 0)
    elif fault == 'negative_stack':
        m.write(count_address, '<q', -1)
    elif fault == 'alias_bag':
        m.write(m.comp + m.off['ConsumableInventoryComponent.ConsumableStacksInAccountStorage'], '<Q', m.o.ptr(m.comp + m.off['ConsumableInventoryComponent.ConsumableStacks']))
    elif fault == 'alias_storages':
        m.write(m.comp + m.off['ConsumableInventoryComponent.ConsumableStacksInCharacterStorage'], '<Q', m.account)
    elif fault == 'duplicate_stack':
        m.write(m.values + 0x28, '<Q', m.stack)
    else:
        seen = [0]

        def changing(h, address, size):
            raw = m.read(h, address, size)
            if raw is not None and address <= count_address < address + size:
                seen[0] += 1
                if seen[0] > 1:
                    raw = bytearray(raw)
                    raw[count_address - address] ^= 1
                    return bytes(raw)
            return raw

        monkeypatch.setattr(consumable, 'read_mem', changing)
    assert m.observe() is None


def test_storage_roots_remain_bound_for_whole_snapshot_recheck(memory):
    m = memory
    evidence = ReadEvidence({'pid': m.source['before']['pid']})
    with bind_evidence(evidence):
        assert m.observe() is not None
    assert evidence.roots[-1]['component'] == 'storage'
    assert evidence.recheck(1)
    m.write(m.comp + m.off['ConsumableInventoryComponent.ConsumableStacksInAccountStorage'], '<Q', 0)
    assert not evidence.recheck(1)
    assert evidence.error == 'component_binding_changed:storage'
