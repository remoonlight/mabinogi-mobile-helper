from concurrent.futures import ThreadPoolExecutor
import threading

from mm_assist.memory import il2cpp
from mm_assist.memory.readers import ui_stack, facility_ui
from test_ui_stack_identity_budget import reader


def prepare(reader, monkeypatch):
    monkeypatch.setattr(ui_stack, 'find_game_pid', lambda: 123)
    monkeypatch.setattr(ui_stack, 'read_identity', lambda *a: {'pid':123,'birth':1})
    monkeypatch.setattr(facility_ui, 'read_active_facility', lambda *a, **k: {'window':9})


def test_native_read_waiting_for_stack_owner_does_not_hold_heap(reader, monkeypatch):
    prepare(reader, monkeypatch)
    native_waiting = threading.Event()
    gate = reader._read_gate
    owner = threading.get_ident()
    class Gate:
        def acquire(self, *a, **k):
            if threading.get_ident() != owner:
                native_waiting.set()
            return gate.acquire(*a, **k)
        def release(self):
            return gate.release()
    reader._read_gate = Gate()
    with ThreadPoolExecutor(max_workers=1) as pool:
        gate.acquire()
        try:
            pending = pool.submit(reader.read_mmml_ui, 'auto')
            assert native_waiting.wait(2)
            announced = il2cpp._UI_MEMORY_READ_PENDING.is_set()
            diagnostic = {}
            nested = reader.read_mmml_ui('auto', diagnostics=diagnostic)
        finally:
            gate.release()
        other = pending.result(timeout=2)
    assert announced
    assert nested and nested['window']==9, diagnostic
    assert other and other['window']==9
    assert not il2cpp._UI_MEMORY_READ_PENDING.is_set()


def test_heap_timeout_releases_reader_gate_and_request(reader, monkeypatch):
    prepare(reader, monkeypatch)
    diagnostic = {}
    with il2cpp.ui_memory_read_slot(timeout_s=.1) as acquired:
        assert acquired
        assert reader.read_mmml_ui('auto', diagnostics=diagnostic) is None
    assert diagnostic['error']=='heap_read_busy'
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(reader.read_mmml_ui, 'auto').result(timeout=2)
    assert result and result['window']==9
    assert not il2cpp._UI_MEMORY_READ_PENDING.is_set()
