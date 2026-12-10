import time

import pytest
from mm_assist.memory import process


def memory(pages=True):
    data=bytearray(b'x'*8192);calls=[]
    def read(handle,address,size):
        calls.append((address,size))
        if not pages and size==4096:return None
        offset=address-0x10000
        return bytes(data[offset:offset+size]) if offset>=0 else None
    return data,calls,read


def snapshot(reader,deadline=None):
    return process.MemorySnapshot(1,reader=reader,deadline=deadline or time.perf_counter()+2)


def test_one_snapshot_reuses_pages_but_rechecks_every_used_field():
    data,calls,read=memory();view=snapshot(read)
    assert view.read(0x10004,4)==b'xxxx'
    assert view.read(0x10006,6)==b'xxxxxx'
    assert calls==[(0x10000,4096)]
    data[0]=ord('y')
    assert view.validate()
    data[10]=ord('z')
    assert not view.validate()


def test_page_boundary_and_next_call_do_not_reuse_old_bytes():
    data,calls,read=memory();first=snapshot(read)
    assert first.read(0x10ffe,4)==b'xxxx'
    assert calls==[(0x10000,4096),(0x11000,4096)]
    data[4096]=ord('y')
    assert first.read(0x11000,1)==b'x'
    assert not first.validate()
    assert snapshot(read).read(0x11000,1)==b'y'


def test_unreadable_page_uses_exact_bytes_and_rechecks_them():
    data,calls,read=memory(pages=False);view=snapshot(read)
    assert view.read(0x10002,3)==b'xxx'
    assert calls==[(0x10000,4096),(0x10002,3)]
    assert view.validate()
    data[2]=ord('y')
    assert not view.validate()


@pytest.mark.parametrize('short',[None,b''])
def test_missing_exact_bytes_and_missing_recheck_are_unknown(short):
    view=snapshot(lambda *a:short)
    with pytest.raises(ValueError):view.read(0x10000,4)
    data,calls,read=memory();view=snapshot(read);view.read(0x10000,4)
    view.reader=lambda *a:short
    assert not view.validate()


def test_expired_snapshot_neither_reads_nor_passes_recheck():
    view=snapshot(lambda *a:pytest.fail('expired read ran'),time.perf_counter()-1)
    with pytest.raises(ValueError):view.read(0x10000,4)
    assert not view.validate()


@pytest.mark.parametrize('address,size',[(0,4),(-1,4),(0x10000,-1),(0x10000,32769)])
def test_invalid_read_ranges_do_not_reach_the_process(address,size):
    view=snapshot(lambda *a:pytest.fail('invalid range reached process'))
    with pytest.raises(ValueError):view.read(address,size)


@pytest.mark.parametrize('case',['chunk_boundary','sparse_pages','mixed_page_and_exact'])
def test_recheck_preserves_fields_at_chunk_boundaries_and_unread_gaps(case):
    data=bytearray(b'x'*36864);calls=[];base=0x10000
    def read(handle,address,size):
        calls.append((address,size))
        if case=='mixed_page_and_exact' and address==base+4096 and size==4096:return None
        offset=address-base
        return bytes(data[offset:offset+size]) if 0<=offset and offset+size<=len(data) else None
    view=snapshot(read)
    if case=='chunk_boundary':
        for offset in range(0,36864,4096):view.read(base+offset+4,4)
        target=base+32768;view.read(target-2,4)
    elif case=='sparse_pages':
        view.read(base+4,4);view.read(base+8196,4);target=base+8196
    else:
        target=base+4096;view.read(target-2,4)
    calls.clear();assert view.validate()
    assert all(size<=32768 for address,size in calls)
    if case=='sparse_pages':assert calls==[(base,4096),(base+8192,4096)]
    data[target-base]=ord('y');diagnostic={}
    assert not view.validate(diagnostic) and diagnostic['error'].startswith('changed:')


@pytest.mark.parametrize('buffer_type',[bytearray,memoryview])
def test_reused_mutable_page_buffer_still_checks_saved_field_bytes(buffer_type):
    data=bytearray(b'x'*4096)
    view=snapshot(lambda *args:data if buffer_type is bytearray else memoryview(data))
    assert view.read(0x10004,4)==b'xxxx'
    data[4]=ord('y');diagnostic={}
    assert not view.validate(diagnostic)
    assert diagnostic['error']=='changed:0x10004/4'
