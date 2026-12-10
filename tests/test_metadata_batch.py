import struct
import time

import pytest

from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects


def memory():
    pages = {}
    def put(address, raw):
        for index, value in enumerate(raw):
            current = address+index
            pages.setdefault(current//4096, bytearray(4096))[current%4096] = value
    def read(handle, address, size):
        try:
            return bytes(pages[(address+i)//4096][(address+i)%4096] for i in range(size))
        except KeyError:
            return None
    snapshot = MemorySnapshot(1, deadline=time.perf_counter()+3, reader=read)
    return put, snapshot, _Objects(snapshot)


@pytest.mark.parametrize('count', [0, 256])
def test_field_table_reads_one_contiguous_span_and_revalidates_every_descriptor(count):
    put, snapshot, objects = memory()
    klass, table = 0x10100, 0x20ff0
    put(klass+0x120, struct.pack('<H', count))
    put(klass+0x80, struct.pack('<Q', table if count else 0))
    for index in range(count):
        label = 0x40100+index*256
        put(table+index*32, struct.pack('<QQQiI', label, 0, klass, 16+index*4, 0))
        put(label, f'field{index}'.encode()+b'\0')
    assert objects.fields(klass) == {f'field{index}':16+index*4 for index in range(count)}
    spans = [key for key in snapshot.checked if table <= key[0] < table+count*32]
    assert spans == ([(table, count*32)] if count else [])
    assert snapshot.validate()
    if count:
        put(table+(count-1)*32+24, struct.pack('<i', 999))
        assert not snapshot.validate()
