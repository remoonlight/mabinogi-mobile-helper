from concurrent.futures import ThreadPoolExecutor
import threading
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process


@pytest.mark.parametrize('failure', ['open', 'enumerate', 'exception'])
def test_failed_module_query_never_publishes_partial_results(monkeypatch, failure):
    closed, calls = [], []
    monkeypatch.setattr(process.kernel32, 'OpenProcess', lambda *args: 0 if failure == 'open' else 77)
    monkeypatch.setattr(process.kernel32, 'CloseHandle', closed.append)
    def enumerate_modules(handle, callback, context):
        calls.append(handle)
        assert callback('D:/game/GameAssembly.dll', 0x10000, 0, None)
        if failure == 'exception':
            raise RuntimeError('enumeration refused')
        return False
    monkeypatch.setattr(process, '_ENUMERATE_MODULES', enumerate_modules)
    if failure == 'exception':
        with pytest.raises(RuntimeError, match='enumeration refused'):
            process.process_modules(123)
    else:
        assert process.process_modules(123) == {}
    assert closed == ([] if failure == 'open' else [77])
    assert calls == ([] if failure == 'open' else [77])


def test_current_process_zero_pid_keeps_snapshot_semantics(monkeypatch):
    opened, closed = [], []
    monkeypatch.setattr(process, 'os', NS(getpid=lambda: 123))
    monkeypatch.setattr(process.kernel32, 'OpenProcess', lambda *args: opened.append(args) or 77)
    monkeypatch.setattr(process.kernel32, 'CloseHandle', closed.append)
    def enumerate_modules(handle, callback, context):
        return callback('D:/game/GameAssembly.dll', 0x10000, 0, None)
    monkeypatch.setattr(process, '_ENUMERATE_MODULES', enumerate_modules)
    assert process.process_modules(0) == {'GameAssembly.dll': (0x10000, 'D:/game/GameAssembly.dll')}
    assert opened == [(process.PROCESS_QUERY_INFORMATION | process.PROCESS_VM_READ, False, 123)]
    assert closed == [77]


def test_query_handle_closes_when_callback_construction_fails(monkeypatch):
    closed = []
    monkeypatch.setattr(process.kernel32, 'OpenProcess', lambda *args: 77)
    monkeypatch.setattr(process.kernel32, 'CloseHandle', closed.append)
    def unavailable(function):
        raise RuntimeError('callback allocation refused')
    monkeypatch.setattr(process, '_MODULE_CALLBACK', unavailable)
    with pytest.raises(RuntimeError, match='callback allocation refused'):
        process.process_modules(123)
    assert closed == [77]


def test_callback_ambiguity_survives_native_enumerator_failure(monkeypatch):
    closed = []
    monkeypatch.setattr(process.kernel32, 'OpenProcess', lambda *args: 77)
    monkeypatch.setattr(process.kernel32, 'CloseHandle', closed.append)
    def enumerate_modules(handle, callback, context):
        assert callback('D:/one/gameassembly.dll', 0x10000, 0, None)
        assert not callback('D:/two/GameAssembly.dll', 0x20000, 0, None)
        return False
    monkeypatch.setattr(process, '_ENUMERATE_MODULES', enumerate_modules)
    with pytest.raises(OSError, match='ambiguous loaded module name: GameAssembly.dll'):
        process.process_modules(123)
    assert closed == [77]


def test_native_module_enumerations_are_serialized(monkeypatch):
    barrier = threading.Barrier(3)
    active, maximum, closed = [0], [0], []
    monkeypatch.setattr(process.kernel32, 'OpenProcess', lambda *args: 77)
    monkeypatch.setattr(process.kernel32, 'CloseHandle', closed.append)
    def enumerate_modules(handle, callback, context):
        active[0] += 1
        maximum[0] = max(maximum[0], active[0])
        try:
            time.sleep(.02)
            return callback('D:/game/GameAssembly.dll', 0x10000, 0, None)
        finally:
            active[0] -= 1
    monkeypatch.setattr(process, '_ENUMERATE_MODULES', enumerate_modules)
    def read():
        barrier.wait(timeout=3)
        return process.process_modules(123)
    with ThreadPoolExecutor(max_workers=3) as workers:
        results = list(workers.map(lambda _: read(), range(3)))
    assert results == [{'GameAssembly.dll': (0x10000, 'D:/game/GameAssembly.dll')}] * 3
    assert maximum == [1] and active == [0] and closed == [77] * 3
