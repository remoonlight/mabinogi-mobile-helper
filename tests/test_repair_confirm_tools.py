from native_geometry import fixture_sha256
import json
import time
from pathlib import Path

import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import repair_ui, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from test_repair_all_confirm_current import current_confirm, native


@pytest.mark.parametrize('equipment,tools,accepted', [(False, True, True), (True, False, True), (False, False, False)])
def test_all_confirmation_accepts_actual_equipment_or_tool_eligibility(current_confirm, equipment, tools, accepted):
    row, put = current_confirm
    o = _Objects(process.MemorySnapshot(1, deadline=time.perf_counter() + 2))
    model = row['fact']['prepare_model']
    put(o.field(model, 'CanRepairEquipments'), '<?', equipment)
    put(o.field(model, 'CanRepairEquipmentTools'), '<?', tools)
    fact = native(row)
    assert bool(fact) is accepted
    if accepted:
        assert fact['profile'] == 'repair_confirm' and fact['buttons']['修理']['usable']
        assert fact['repair_type'] == 1 and fact['cost'] == 5590


@pytest.mark.parametrize('fault', ['unknown_tools', 'disabled_component', 'poor', 'empty', 'wrong_type'])
def test_tools_only_confirmation_keeps_native_readiness_checks(current_confirm, fault):
    row, put = current_confirm
    o = _Objects(process.MemorySnapshot(1, deadline=time.perf_counter() + 2))
    model = row['fact']['prepare_model']
    component = row['fact']['identity'][2]
    put(o.field(model, 'CanRepairEquipments'), '<?', False)
    put(o.field(model, 'CanRepairEquipmentTools'), '<B', 255 if fault == 'unknown_tools' else 1)
    if fault == 'disabled_component':
        put(o.field(component, 'isConfirmButtonEnabled'), '<?', False)
    elif fault == 'poor':
        put(o.field(model, 'CurrentMoney'), '<q', 1)
    elif fault == 'empty':
        put(o.field(o.link(model, 'RepairableEquipments'), '_size'), '<i', 0)
    elif fault == 'wrong_type':
        put(o.field(component, 'type'), '<i', 0)
    assert native(row) is None


def test_current_two_tools_green_confirmation_replays_original_memory(monkeypatch):
    path = Path(__file__).parent / 'fixtures/prefab_controls/repair_confirm_tools_20261208.json'
    row = json.loads(path.read_text('utf8'))
    assert row['input_count'] == 0 and row['stop_before'] == row['stop_after']
    assert row['before']['process_identity'] == row['after']['process_identity']
    assert row['window_unchanged'] and row['snapshots'][-1]['validations'] == [True]
    assert fixture_sha256(path.with_suffix('.png')) == row['image_sha256']
    flags = row['observed']['confirm']['flags']
    assert flags == {'CanRepairEquipments': False, 'CanRepairEquipmentTools': True}
    data = {}
    for field in row['snapshots'][-1]['fields']:
        for i, value in enumerate(bytes.fromhex(field['hex'])):
            address = field['address'] + i
            assert address not in data or data[address] == value
            data[address] = value
    def read(handle, address, size):
        try:
            return bytes(data[address + i] for i in range(size))
        except KeyError:
            if size == 4096:
                return None
            raise AssertionError(f'unrecorded field {address:#x}/{size}')
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(repair_ui, 'resolve_klass', lambda h, ga, rva: row['klasses'][str(rva)])
    fact = repair_ui.read_repair(1, row['before']['process_identity']['module_base'],
        parse_int(ui_stack._cfg()['typeinfo_rva']['UIAPI']), 1920, 1440, all_equipment=True, budget_s=3)
    assert fact == {k: v for k, v in row['samples'][-1]['fact'].items() if k not in {'game_pid', 'process_identity'}}
    assert fact['cost'] == 672 and fact['repairable_count'] == 2 and fact['buttons']['修理']['usable']
