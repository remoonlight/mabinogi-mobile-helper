import json
import struct
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import consumable as bag_mod, system_containers, living_skill_ui


@pytest.fixture
def current_bag(monkeypatch):
    source = json.loads((Path(__file__).parent / 'fixtures/consumable_current_20261210.json').read_bytes())
    data = {}
    for row in source['memory_fields']:
        for i, value in enumerate(bytes.fromhex(row['hex'])):
            address = row['address'] + i
            assert address not in data or data[address] == value
            data[address] = value
    def read(h, address, size):
        try:
            return bytes(data[address+i] for i in range(size))
        except KeyError:
            return None
    def write(address, fmt, value):
        for i, byte in enumerate(struct.pack(fmt, value)):
            data[address+i] = byte
    monkeypatch.setattr(bag_mod, 'read_mem', read)
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(bag_mod, '_cfg', lambda: source['config'])
    monkeypatch.setattr(bag_mod, 'module_base', lambda *a: source['ga'])
    monkeypatch.setattr(system_containers, 'resolve_klass', lambda h,ga,rva: source['klasses'][str(rva)])
    monkeypatch.setattr(living_skill_ui, '_FIELD_LAYOUT_CACHE', {}, raising=False)
    off = {k:int(v,0) for k,v in source['config']['offsets'].items()}
    curry, = (row for row in source['rows'] if row['name'] == '咖哩飯')
    return NS(source=source, data=data, read=read, write=write, off=off, curry=curry,
              observe=lambda: bag_mod.read_consumable_counts(1, source['before']['pid'], allow_scan=False))


def install_stale_candidate(monkeypatch, m):
    namespace = bag_mod.read_consumable_counts.__globals__
    stale = m.source['cached_comp']
    for name, value in {
        '_BAG_PID':m.source['before']['pid'], '_BAG_COMP':stale,
        'load_hint':lambda *a:stale, 'save_hint':lambda *a:None,
        'read_sc_component':lambda *a:stale, 'resolve_klass':lambda *a:0x10000,
        'read_ptr':lambda h,addr:0x10000,
        '_decode_bag':lambda *a:{'咖哩飯':1},
        'module_base':lambda *a:m.source['ga'], '_cfg':lambda:m.source['config'],
    }.items():
        monkeypatch.setitem(namespace, name, value)


def test_current_bound_bag_reads_actual_five_curry_not_old_valid_one(current_bag, monkeypatch):
    m = current_bag
    assert m.source['validation'] and m.source['before'] == m.source['after']
    assert m.source['old']['咖哩飯'] == 1 and m.source['current']['咖哩飯'] == 5
    assert m.source['cached_comp'] != m.source['current_comp']
    install_stale_candidate(monkeypatch, m)
    assert m.observe() == m.source['current']


def test_same_component_count_change_is_reflected_next_read(current_bag):
    m = current_bag
    assert m.observe()['咖哩飯'] == 5
    m.write(m.curry['stack'] + m.off['ConsumableStack.Count'], '<q', 6)
    assert m.observe()['咖哩飯'] == 6


def test_same_name_separate_stacks_are_summed(current_bag):
    m = current_bag
    other = next(row for row in m.source['rows'] if row['name'] != '咖哩飯')
    m.write(other['stack'] + m.off['ConsumableStack.SheetData'], '<Q', m.curry['sheet'])
    m.write(other['stack'] + m.off['ConsumableStack.Count'], '<q', 2)
    assert m.observe()['咖哩飯'] == 7


@pytest.mark.parametrize('fault', ['owner', 'negative', 'unreadable', 'changed'])
def test_invalid_current_bag_does_not_fall_back_to_valid_old_candidate(current_bag, monkeypatch, fault):
    m = current_bag
    install_stale_candidate(monkeypatch, m)
    if fault == 'owner':
        m.write(m.source['current_comp'], '<Q', 0)
    elif fault == 'negative':
        m.write(m.curry['stack'] + m.off['ConsumableStack.Count'], '<q', -1)
    elif fault == 'unreadable':
        del m.data[m.curry['stack'] + m.off['ConsumableStack.Count']]
    else:
        original = bag_mod.MemorySnapshot.validate
        def change(snapshot, diagnostics=None):
            m.write(m.curry['stack'] + m.off['ConsumableStack.Count'], '<q', 8)
            return original(snapshot, diagnostics)
        monkeypatch.setattr(bag_mod.MemorySnapshot, 'validate', change)
    assert m.observe() is None


def test_actual_curry_count_flows_into_needed_foods_and_ingredients(current_bag):
    from mm_assist.life_plan.controller import LifeController
    from mm_assist.life_plan.types import LifeSnapshot
    from mm_assist.life_plan.bar_ui import format_life_needs_block
    text = format_life_needs_block(LifeController(snapshot=LifeSnapshot(ok=True, items=current_bag.observe())))
    assert '咖哩飯 5/4' in text


@pytest.mark.parametrize('count,expected', [(0, {}), (-1, None), (4097, None)])
def test_only_verified_empty_dictionary_is_empty_stock(current_bag, count, expected):
    m = current_bag
    comp = m.source['current_comp']
    address = comp + m.off['ConsumableInventoryComponent.ConsumableStacks']
    bag = int.from_bytes(m.read(1, address, 8), 'little')
    m.write(bag + m.off['MMDictionary.count'], '<i', count)
    assert m.observe() == expected


def test_repeated_stack_pointer_is_not_counted_twice(current_bag):
    m = current_bag
    comp = m.source['current_comp']
    bag = int.from_bytes(m.read(1, comp + m.off['ConsumableInventoryComponent.ConsumableStacks'], 8), 'little')
    values = int.from_bytes(m.read(1, bag + m.off['MMDictionary.values'], 8), 'little')
    first = int.from_bytes(m.read(1, values + 0x20, 8), 'little')
    m.write(values + 0x28, '<Q', first)
    assert m.observe() is None
