import threading

import pytest

from mm_assist.memory.readers import facility_ui, ui_stack


@pytest.fixture
def reader(monkeypatch):
    value = ui_stack.Il2CppUiStackReader()
    value._h, value._pid, value._ga = 7, 123, 456
    monkeypatch.setattr(ui_stack, 'find_game_pid', lambda: 123)
    monkeypatch.setattr(ui_stack, 'read_identity', lambda h, pid: {'pid': pid, 'birth': 1, 'verified': True})
    monkeypatch.setattr(facility_ui, 'read_active_facility', lambda *a, **k: {'window': 9})
    monkeypatch.setattr(ui_stack, 'close_handle', lambda *a: None)
    return value


def test_background_world_reset_waits_until_native_read_finishes(reader, monkeypatch):
    reading, closing, release, closed = (threading.Event() for _ in range(4))
    results, failures, handles = [], [], []
    def identity(handle, pid):
        handles.append((handle, pid))
        if len(handles) == 1:
            reading.set()
            assert release.wait(2)
        return {'pid': pid, 'birth': 1, 'verified': True}
    monkeypatch.setattr(ui_stack, 'read_identity', identity)
    def read():
        try:results.append(reader.read_facility_ui())
        except BaseException as error:failures.append(error)
    def reset():
        closing.set()
        reader.close()
        closed.set()
    worker = threading.Thread(target=read)
    resetter = threading.Thread(target=reset)
    worker.start()
    try:
        assert reading.wait(2)
        resetter.start()
        assert closing.wait(2)
        assert not closed.wait(.05)
    finally:
        release.set()
        worker.join(2)
        if resetter.ident is not None:resetter.join(2)
    assert not failures and not worker.is_alive() and not resetter.is_alive()
    assert results[0]['window'] == 9 and handles == [(7,123),(7,123)]
    assert closed.is_set() and reader._h is None and reader._native_epoch == 1


def test_close_is_reentrant_during_ensure_and_reopens_without_old_handle(reader, monkeypatch):
    reader.close()
    def ensure():
        reader.close()
        reader._h, reader._pid, reader._ga = 8, 123, 456
        return True
    monkeypatch.setattr(reader, '_ensure', ensure)
    handles = []
    monkeypatch.setattr(ui_stack, 'read_identity', lambda h, pid: handles.append(h) or {'pid': pid,'birth': 1})
    assert reader.read_facility_ui()['window'] == 9
    assert handles == [8, 8] and reader._native_epoch == 2


@pytest.mark.parametrize('stage', ['before', 'after'])
def test_actual_selected_process_change_still_discards_native_fact(reader, monkeypatch, stage):
    calls = []
    def selected():
        calls.append(True)
        return 999 if stage == 'before' or len(calls) > 1 else 123
    monkeypatch.setattr(ui_stack, 'find_game_pid', selected)
    diagnostics = {}
    assert reader.read_facility_ui(diagnostics=diagnostics) is None
    assert diagnostics['error'] == ('selected_process_changed' if stage == 'before' else 'process_binding_changed')
