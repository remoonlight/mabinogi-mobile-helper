import json
import time
from pathlib import Path

import pytest

from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.inventory_ui import _weight_button
from mm_assist.memory.readers.living_skill_ui import _Objects


def test_current_footer_geometry_covers_the_failed_copper_click():
    row = json.loads((Path(__file__).parent / 'fixtures/prefab_controls/inventory_footer_20261209.json').read_text('utf8'))
    memory = {}
    fields = [(f['address'], bytes.fromhex(f['hex'])) for f in row['memory_fields']]
    for base, raw in sorted(fields, key=lambda pair: -len(pair[1])):
        memory.update((base+i, value) for i, value in enumerate(raw))
    def read(handle, address, size):
        try:
            return bytes(memory[address+i] for i in range(size))
        except KeyError:
            return None
    snapshot = MemorySnapshot(1, deadline=time.perf_counter()+3, reader=read)
    footer = _weight_button(_Objects(snapshot), row['ui'], *row['screen_size'])
    assert footer['rect'] == pytest.approx(row['footer']['rect']) and snapshot.validate()
    x, y = row['failed_click']
    for rect in (footer['rect'], row['copper_before']['rect']):
        rx, ry, rw, rh = rect
        assert rx < x < rx+rw and ry < y < ry+rh
    assert sum(row['viewport_after'][i] for i in (1,3)) == pytest.approx(footer['rect'][1])
