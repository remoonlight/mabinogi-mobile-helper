import importlib.util
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception import scene
from test_native_menu_nav import monitor


@pytest.mark.parametrize('menu_open',[False,True,None])
@pytest.mark.parametrize('ready',[False,True])
def test_full_status_uses_memory_without_grabbing_a_frame(monitor,monkeypatch,menu_open,ready):
    mon,threads=monitor;win=NS(hwnd=123,width=64,height=48)
    mon._scene_mem.read=lambda **kw:MemSceneInfo(menu_open=menu_open)
    monkeypatch.setattr(mon,'_stack_snap',lambda:UiStackSnap(names=[],ready=ready,sampled_ts=time.time()))
    def forbidden(*a,**kw):pytest.fail('status classification used an image')
    monkeypatch.setattr(mon,'ensure_frame',lambda _:NS(to_window=lambda:win,grab=forbidden))
    snap=mon.tick(win)
    assert snap.pixel_hints==[] and snap.ocr_ms==0 and snap.blob_sample==''
    assert snap.ui=='unknown' and snap.ui_source=='unknown' and not threads


@pytest.mark.parametrize('ms',[None,MemSceneInfo(menu_open=False),MemSceneInfo(menu_open=False,ui_stack_ready=True)])
def test_unverified_empty_stack_cannot_become_main_hud(ms):
    result=scene.classify_ui_mode(ms)
    assert result[0]=='unknown' and result[-1]=='unknown'


@pytest.mark.parametrize('node,expected',[('EquipmentInventoryUIInstance','inventory'),('NewProfileUIInstance','menu'),
    ('LivingSkillUIInstance','menu'),('EquipmentRepairUIInstance','menu'),('MapUIInstance','map_region')])
def test_current_native_stack_classifies_without_visual_samples(node,expected):
    ms=MemSceneInfo(ui_stack_names=(node,),ui_stack_ready=True,status='ok')
    result=scene.classify_ui_mode(ms)
    assert result[0]==expected and result[-1]=='mem'


def test_verified_empty_stack_is_main_hud():
    result=scene.classify_ui_mode(MemSceneInfo(ui_stack_ready=True,ui_stack_empty_ok=True,status='ok'))
    assert result[0]=='hud' and result[-1]=='mem'


def test_unready_tick_does_not_reuse_previous_page_or_region(monitor,monkeypatch):
    mon,threads=monitor
    mon.last=scene.SceneSnapshot(ui='inventory',ui_source='mem',geo='杜巴頓')
    monkeypatch.setattr(mon,'_stack_snap',lambda:UiStackSnap(names=[],ready=False,error='pending'))
    snap=mon.tick_lean(NS(hwnd=123,width=64,height=48))
    assert snap.ui=='unknown' and snap.ui_source=='unknown'
    assert snap.geo!='杜巴頓' and not threads


@pytest.mark.parametrize('error',['stack_read_reused','stack_read_failed'])
def test_failed_stack_cannot_publish_cached_page_names(monitor,monkeypatch,error):
    mon,threads=monitor
    mon._scene_mem.read=lambda **kw:MemSceneInfo(status='ok')
    monkeypatch.setattr(mon,'_stack_snap',lambda:UiStackSnap(names=['EquipmentInventoryUIInstance'],ready=True,error=error))
    snap=mon.tick_lean(NS(hwnd=123,width=64,height=48))
    assert not mon.last_ms.ui_stack_ready and mon.last_ms.ui_stack_error==error
    assert snap.ui=='unknown' and snap.ui_source=='unknown' and snap.ui_relation=='未知'
    assert not threads


def test_retired_visual_status_helpers_are_not_available():
    assert importlib.util.find_spec('mm_assist.perception.ui_mode_fp') is None
    assert not any(hasattr(scene,name) for name in ('_ocr_scaled','_pixel_hints','skip_fullframe_ocr_on_main_hud'))
