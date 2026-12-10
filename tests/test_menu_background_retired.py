import importlib.util
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception.scene import SceneMonitor
from test_native_menu_nav import monitor


@pytest.mark.parametrize('menu_open',[False,True,None])
@pytest.mark.parametrize('names',[[],['SystemMenuUIState']])
@pytest.mark.parametrize('ready',[False,True])
def test_lean_scene_never_starts_a_menu_image_worker(monitor,monkeypatch,menu_open,names,ready):
    mon,threads=monitor
    mon._scene_mem.read=lambda **kw:MemSceneInfo(menu_open=menu_open)
    monkeypatch.setattr(mon,'_stack_snap',lambda:UiStackSnap(names=names,ready=ready,sampled_ts=time.time()))
    captures=[]
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**kw:captures.append(kw))
    mon.tick_lean(NS(hwnd=123,width=64,height=48))
    for worker in threads:worker.join(2)
    assert not threads and not captures


def test_retired_menu_image_api_has_no_production_entry():
    assert importlib.util.find_spec('mm_assist.perception.menu_icons') is None
    assert not hasattr(SceneMonitor,'_maybe_refresh_menu_nav')


