from types import SimpleNamespace as NS
import importlib.util

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import hud_action,ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.perception.ocr import OcrLine


def setup_wait(monkeypatch,*,value=False,fault='',dialog_at=None):
    wall=[0.];calls={'scene':0,'stop':0,'scene_close':0,'stop_close':0,'snap':0}
    win=NS(hwnd=123,width=1920,height=1440)
    monkeypatch.setattr(maps.time,'time',lambda:wall[0])
    monkeypatch.setattr(maps.time,'sleep',lambda seconds:wall.__setitem__(0,wall[0]+seconds))
    monkeypatch.setattr('mm_assist.tool_repair.op_cancelled',lambda:fault=='cancelled')
    monkeypatch.setattr(process,'pid_from_hwnd',lambda hwnd:101)
    monkeypatch.setattr(maps,'refresh_window',lambda original:original)
    def close(kind):calls[kind+'_close']+=1
    identity={'pid':101,'birth':1,'verified':True}
    def read_scene(**kw):
        assert kw=={'force':True};calls['scene']+=1
        names=['HudUIStepState']
        if dialog_at is not None and wall[0]>=dialog_at:names+=['DialogueInteractionUIState']
        return ui_stack.UiStackSnap(names=names,ready=True,sampled_ts=wall[0],process_identity=identity)
    def read_stop(**kw):
        calls['stop']+=1
        if fault=='exception':raise OSError('unready')
        return None if value is None else {'stop_visible':value,'game_pid':999 if fault=='pid' else 101,
                                           'process_identity':identity}
    monkeypatch.setattr(ui_stack,'Il2CppUiStackReader',lambda:NS(read=read_scene,close=lambda:close('scene')))
    monkeypatch.setattr(hud_action,'Il2CppHudActionReader',lambda:NS(read_stop_state=read_stop,close=lambda:close('stop')))
    def snap(*a,**kw):
        calls['snap']+=1
        if fault=='snapshot':raise RuntimeError('snapshot failed')
        return win,object(),[OcrLine('停止',1,[[0,0],[10,0],[10,10],[0,10]])],{}
    monkeypatch.setattr(maps,'snap',snap)
    if fault=='snapshot':
        monkeypatch.setattr(maps,'refresh_window',lambda original:(_ for _ in ()).throw(RuntimeError('snapshot failed')))
    return win,wall,calls


def test_native_idle_cannot_be_overridden_by_ocr_stop(monkeypatch):
    win,_,calls=setup_wait(monkeypatch)
    ok,state,detail=maps.wait_stop_then_dialog(None,win,timeout_s=3,idle_abort_s=1)
    assert not ok and state=='hud' and 'idle_abort' in detail
    assert calls['stop']>=3 and calls['stop_close']==calls['scene_close']==1


@pytest.mark.parametrize('fault,value',[('',None),('exception',True),('pid',False),('',0)])
def test_unknown_native_stop_is_neither_movement_nor_idle(monkeypatch,fault,value):
    win,_,calls=setup_wait(monkeypatch,value=value,fault=fault)
    ok,state,detail=maps.wait_stop_then_dialog(None,win,timeout_s=2,idle_abort_s=.5)
    assert not ok and state=='unknown' and 'timeout' in detail and 'saw_stp1=False' in detail
    assert calls['stop']>0 and calls['stop_close']==calls['scene_close']==1


def test_native_movement_waits_for_actual_dialogue_and_reuses_readers(monkeypatch):
    win,wall,calls=setup_wait(monkeypatch,value=True,dialog_at=2)
    ok,state,detail=maps.wait_stop_then_dialog(None,win,timeout_s=3,idle_abort_s=.5)
    assert ok and state=='dialog' and 'stp=True' in detail and wall[0]>=2
    assert calls['stop']>=4 and calls['stop_close']==calls['scene_close']==1


def test_cancelled_map_wait_closes_readers_without_sampling(monkeypatch):
    win,_,calls=setup_wait(monkeypatch,fault='cancelled')
    assert maps.wait_stop_then_dialog(None,win)==(False,'unknown','cancelled')
    assert calls['stop']==calls['scene']==calls['snap']==0
    assert calls['stop_close']==calls['scene_close']==1


def test_map_wait_releases_native_reader_after_snapshot_failure(monkeypatch):
    win,_,calls=setup_wait(monkeypatch,fault='snapshot')
    with pytest.raises(RuntimeError,match='snapshot failed'):maps.wait_stop_then_dialog(None,win)
    assert calls['stop_close']==calls['scene_close']==1


def test_movement_finished_during_slow_stack_uses_new_native_state(monkeypatch):
    win,wall,_=setup_wait(monkeypatch)
    original=ui_stack.Il2CppUiStackReader()
    def delayed(*a,**kw):
        if wall[0]==0:wall[0]+=6
        return original.read(*a,**kw)
    monkeypatch.setattr(ui_stack,'Il2CppUiStackReader',lambda:NS(read=delayed,close=original.close))
    monkeypatch.setattr(hud_action,'Il2CppHudActionReader',lambda:NS(close=lambda:None,read_stop_state=lambda **kw:
        {'stop_visible':wall[0]<5,'game_pid':101,'process_identity':{'pid':101,'birth':1,'verified':True}}))
    ok,state,detail=maps.wait_stop_then_dialog(None,win,timeout_s=1)
    assert not ok and state=='hud' and 'saw_stp1=False' in detail


def test_legacy_hud_image_module_is_retired():
    assert importlib.util.find_spec('mm_assist.perception.hud_sense') is None
