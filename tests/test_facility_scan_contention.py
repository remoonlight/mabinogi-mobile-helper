from contextlib import contextmanager

from mm_assist.memory import il2cpp
from test_scene_owner import arena


def test_owned_scene_yields_to_shared_reader_without_starting_a_map_scan(monkeypatch):
    reader,*_=arena(monkeypatch)
    assert reader._read_once().status=='ok'
    original=il2cpp.ui_memory_read_slot;timeouts=[]
    @contextmanager
    def busy(*,timeout_s):
        timeouts.append(timeout_s)
        yield False
    monkeypatch.setattr(il2cpp,'ui_memory_read_slot',busy)
    assert reader._read_once().status=='owner_unready' and timeouts==[0]
    assert reader._owner_error=='owner reader busy'
    assert all(reader._objs[name]==[] for name in reader._owner_keys)
    monkeypatch.setattr(il2cpp,'ui_memory_read_slot',original)
    assert reader._read_once().status=='ok' and not reader._owner_error
