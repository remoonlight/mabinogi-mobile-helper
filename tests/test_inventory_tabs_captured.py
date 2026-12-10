import json
import struct
import time
from pathlib import Path

import pytest

from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.inventory_ui import _tabs
from mm_assist.memory.readers.living_skill_ui import _Objects


@pytest.fixture
def captured_tabs():
    row = json.loads((Path(__file__).parent / 'fixtures/prefab_controls/inventory_tabs_current_20261208.json').read_text('utf8'))
    fields = {f['address']: bytes.fromhex(f['hex']) for f in row['memory_fields']}
    def tabs():
        memory = {}
        for base, data in sorted(fields.items(), key=lambda pair: -len(pair[1])):
            memory.update((base+i, value) for i, value in enumerate(data))
        def read(handle, address, size):
            try:
                return bytes(memory[address+i] for i in range(size))
            except KeyError:
                return None
        snapshot = MemorySnapshot(1, deadline=time.perf_counter()+3, reader=read)
        result = _tabs(_Objects(snapshot), row['ui'], *row['screen_size'])
        assert snapshot.validate()
        return result
    return row, fields, tabs


def test_current_inventory_props_label_binds_its_actual_button(captured_tabs):
    row, fields, tabs = captured_tabs
    result = tabs()
    assert set(result) == {'分页:道具'}
    hit = result['分页:道具']
    assert hit['control'] == row['tabs'][2]['raw'] and hit['usable']
    assert hit['rect'] == pytest.approx([1372.8, 1281.6, 134.4, 120])


@pytest.mark.parametrize('fault', ['inactive', 'different_caption', 'disabled', 'wrong_graphic_type'])
def test_current_inventory_tab_rejects_invalid_caption_or_button(captured_tabs, fault):
    row, fields, tabs = captured_tabs
    raw = row['tabs'][2]['raw']
    text = row['tabs'][2]['colors'][1]['values']['Elements']['items'][0]['targets']['TargetGraphic']['ptr']
    def pointer(address):
        return struct.unpack('<Q', fields[address])[0]
    if fault == 'inactive':
        fields[pointer(text+0x10)+0x39] = b'\0'
    elif fault == 'different_caption':
        string = pointer(text+0xe0)
        fields[string+0x14] = '其他'.encode('utf-16-le')
    elif fault == 'disabled':
        fields[raw+152] = struct.pack('<i', 4)
    else:
        image = row['tabs'][2]['colors'][0]['values']['Elements']['items'][0]['targets']['TargetGraphic']['ptr']
        fields[text] = fields[image]
    result = tabs()
    if fault == 'disabled':
        assert result['分页:道具']['usable'] is False
    else:
        assert '分页:道具' not in result
