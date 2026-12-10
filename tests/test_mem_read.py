from __future__ import annotations

import ctypes
import threading

from mm_assist.memory.process import read_chunk, read_mem, read_mem_into


def test_read_chunk_reuses_buffer(monkeypatch):
    from mm_assist.memory import process as mr

    monkeypatch.setattr(mr, '_RPM_TLS', threading.local())
    monkeypatch.setattr(mr, '_RPM_TLS_MAX', 4096)
    fill, status, reported = 0xAB, 1, None
    calls = []
    def fake_rpm(hproc, addr, dest, size, nread_ptr):
        calls.append((hproc, addr.value, size))
        ctypes.cast(nread_ptr, ctypes.POINTER(ctypes.c_size_t)).contents.value = size if reported is None else reported
        ctypes.memset(dest, fill, size)
        return status

    monkeypatch.setattr(mr.kernel32, "ReadProcessMemory", fake_rpm)
    buf = (ctypes.c_char * 16)()
    got = read_mem_into(1, 0x1000, buf, 16)
    assert got == 16
    assert buf[0] == b"\xab"
    chunk = read_chunk(1, 0x1000, 8)
    assert chunk is not None
    ba, n = chunk
    assert n == 8
    assert ba[0] == 0xAB
    raw = read_mem(1, 0x1000, 8)
    assert type(raw) is bytes and raw == b"\xab" * 8
    fill = 0xCD
    assert read_chunk(1, 0x1000, 8)[0] is ba
    assert read_mem(1, 0x1000, 8) == b"\xcd" * 8
    assert raw == b"\xab" * 8
    assert read_mem(1, 0x1000, 4096) == b"\xcd" * 4096
    large, n = read_chunk(1, 0x1000, 4097)
    assert n == len(large) == 4097 and large is not ba
    assert read_chunk(1, 0x1000, 8)[0] is ba
    assert read_mem(1, 0x1000, 4097) == b"\xcd" * 4097
    emitted = len(calls)
    for size in (0, -1):
        assert read_mem_into(1, 0x1000, buf, size) == 0
        assert read_chunk(1, 0x1000, size) is None
        assert read_mem(1, 0x1000, size) is None
    assert len(calls) == emitted
    for status, reported in ((0, 16), (1, 0)):
        assert read_mem_into(1, 0x1000, buf, 16) == 0
        assert read_chunk(1, 0x1000, 16) is None
        assert read_mem(1, 0x1000, 16) is None
    status, reported = 1, 3
    assert read_mem_into(1, 0x1000, buf, 16) == 3
    assert read_chunk(1, 0x1000, 16)[1] == 3
    assert read_mem(1, 0x1000, 16) == b"\xcd" * 3
