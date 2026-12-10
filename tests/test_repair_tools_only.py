import json
import time
from pathlib import Path

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import repair_ui
from mm_assist.memory.readers.living_skill_ui import _Objects

@pytest.fixture
def tools_only(monkeypatch):
    row = json.loads((Path(__file__).parent / 'fixtures/prefab_controls/repair_tools_only_20261208.json').read_text('utf8'))
    data = {}
    for field in row['memory_fields']:
        for i, byte in enumerate(bytes.fromhex(field['hex'])):
            address = field['address'] + i
            assert address not in data or data[address] == byte
            data[address] = byte
    def read(handle, address, size):
        try:
            return bytes(data[address + i] for i in range(size))
        except KeyError:
            return None
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(repair_ui, 'resolve_klass', lambda h, ga, rva: row['klasses'][str(rva)])
    def put(address, value):
        data[address] = value
    return row, put

def read(row):
    return repair_ui.read_repair(1, row['ga'], row['rva'], 1920, 1440, budget_s=2, all_equipment=True)

def test_recorded_tools_only_damage_enables_all_repair(tools_only):
    row, _ = tools_only
    assert row['flags']['CanRepairAllEquipments'] is False
    assert row['flags']['CanRepairAllEquipmentTools'] is True
    assert row['fact']['buttons'][repair_ui.ALL]['usable'] is False
    result = read(row)
    assert result
    assert result['buttons'][repair_ui.ALL]['usable'] is True
    for key in ['identity', 'screen_size']:
        assert result[key] == row['fact'][key]
    assert result['buttons'][repair_ui.ALL]['rect'] == row['fact']['buttons'][repair_ui.ALL]['rect']

@pytest.mark.parametrize('value', [0, 2])
def test_tools_false_or_invalid_does_not_enable_repair(tools_only, value):
    row, put = tools_only
    o = _Objects(process.MemorySnapshot(1, deadline=time.perf_counter() + 2))
    put(o.field(row['fact']['identity'][5], 'CanRepairAllEquipmentTools'), value)
    result = read(row)
    if value == 0:
        assert result and result['buttons'][repair_ui.ALL]['usable'] is False
    else:
        assert result is None

def test_tools_flag_does_not_override_disabled_button(tools_only):
    row, put = tools_only
    from mm_assist.memory.readers.button_hits import load_config
    button = row['fact']['identity'][-1]
    put(button + load_config()['offsets']['ButtonControl.enabled'], 0)
    result = read(row)
    assert result and result['buttons'][repair_ui.ALL]['usable'] is False
