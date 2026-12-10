import pytest
from mm_assist.memory import process


@pytest.mark.parametrize('pid,handle,base,error',[
    (None,None,None,'process_not_found'),(1,None,None,'open_process_failed'),
    (1,2,None,'gameassembly_not_found'),(1,2,3,None)])
def test_reader_keeps_attach_errors_and_closes_unbound_handle(monkeypatch,pid,handle,base,error):
    closed=[]
    monkeypatch.setattr(process,'find_game_pid',lambda:pid)
    monkeypatch.setattr(process,'open_process',lambda p:handle)
    monkeypatch.setattr(process,'find_module_base',lambda *a:base)
    monkeypatch.setattr(process,'close_handle',closed.append)
    reader=process.ProcessReader()
    assert reader._ensure() is (error is None)
    assert reader.last_error==error
    assert closed==([2] if handle and not base else [])
    if error is None:
        assert (reader._pid,reader._h,reader._ga)==(1,2,3)
        monkeypatch.setattr(process,'find_game_pid',lambda:pytest.fail('unneeded reattach'))
        assert reader._ensure()
        reader.close()
        assert closed==[2] and reader._h is None
