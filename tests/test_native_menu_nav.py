import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import load_config
from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception.scene import SceneMonitor


@pytest.fixture
def monitor(monkeypatch):
    mon = SceneMonitor(load_config())
    mon._mem = NS(read=lambda **k: None, last_error='pending', resolving=False, close=lambda: None)
    mon._scene_mem = NS(read=lambda **k: None, _cache=None, _pause_resolve=False,
                        resolving=False, close=lambda: None)
    for name in ('_refresh_icons', '_maybe_kick_stop_sampler'):
        monkeypatch.setattr(mon, name, lambda *a, **k: None)
    threads = []
    original = threading.Thread
    def thread(**kwargs):
        worker = original(**kwargs)
        threads.append(worker)
        return worker
    monkeypatch.setattr(threading, 'Thread', thread)
    yield mon, threads
    mon.close()
    for worker in threads:
        worker.join(2)
        assert not worker.is_alive()


def skill_stack(detail=False):
    name = 'hoe_card_buttons' if detail else 'mine'
    native = json.loads((Path(__file__).parent/'fixtures/living_skill'/f'{name}.json').read_text(encoding='utf8'))['fact']
    names = ['NewProfileUIInstance', 'LivingSkillUIInstance']
    if detail:
        names.append('DetailCardUIInstance')
    return UiStackSnap(names=names, ready=True, sampled_ts=time.time(), mmml_view=native)


@pytest.mark.parametrize('detail', [False, True, 'recipe'])
@pytest.mark.parametrize('full', [False, True])
def test_native_tick_never_runs_menu_or_fullframe_ocr(monitor, monkeypatch, detail, full):
    mon, threads = monitor
    mon._scene_mem.read = lambda **k: MemSceneInfo()
    if detail=='recipe':
        from test_native_recipe_page import current_view
        view=current_view()
        stack=UiStackSnap(names=view.ui_stack_names,ready=True,sampled_ts=time.time(),mmml_view=view.mmml_view)
    else:stack=skill_stack(detail)
    monkeypatch.setattr(mon, '_stack_snap', lambda: stack)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client', lambda *a, **k: pytest.fail('extra capture'))
    win = NS(hwnd=123, width=64, height=48)
    image = np.zeros((48, 64, 3), dtype=np.uint8)
    monkeypatch.setattr(mon, 'ensure_frame', lambda _: NS(grab=lambda _: image, to_window=lambda: win))
    snap = mon.tick(win) if full else mon.tick_lean(win)
    assert mon.last_ms.mmml_view is not None
    assert not hasattr(mon,'_menu_nav_line')
    assert snap.ui_relation == ('制作-加工-加工详情' if detail=='recipe' else '角色-生活技能')
    assert threads == []


@pytest.mark.parametrize('detail',[False,True])
@pytest.mark.parametrize('full',[False,True])
def test_skill_stack_without_native_fact_does_not_start_ocr_workers(monitor,monkeypatch,detail,full):
    mon,threads=monitor;stack=skill_stack(detail);stack.mmml_view=None
    mon._scene_mem.read=lambda **k:MemSceneInfo()
    monkeypatch.setattr(mon,'_stack_snap',lambda:stack)
    win=NS(hwnd=123,width=64,height=48);image=np.zeros((48,64,3),dtype=np.uint8)
    monkeypatch.setattr(mon,'ensure_frame',lambda _:NS(grab=lambda _:image,to_window=lambda:win))
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:image)
    mon.tick(win) if full else mon.tick_lean(win)
    for worker in threads:worker.join(2)
    assert not threads and not hasattr(mon,'_menu_nav_line')
    assert mon.last_ms.mmml_view is None


def test_reused_profile_stack_waits_without_menu_recognition(monitor, monkeypatch):
    mon, threads = monitor
    monkeypatch.setattr(mon, '_stack_snap', lambda: UiStackSnap(
        names=['NewProfileUIInstance'], ready=True, sampled_ts=time.time(), error='stack_read_reused'))
    calls = []
    monkeypatch.setattr('mm_assist.platform.capture.grab_client', lambda *a, **k: np.zeros((20, 20, 3)))
    mon.tick_lean(NS(hwnd=123, width=64, height=48))
    assert threads==[] and calls==[] and not hasattr(mon,'_menu_nav_line')


@pytest.mark.parametrize('root',['NewProfileUIState','NewProfileUIInstance','LivingSkillUIState'])
@pytest.mark.parametrize('full',[False,True])
def test_current_shell_without_native_fact_does_not_start_image_workers(monitor,monkeypatch,root,full):
    mon,threads=monitor
    mon._scene_mem.read=lambda **kw:MemSceneInfo()
    monkeypatch.setattr(mon,'_stack_snap',lambda:UiStackSnap(names=[root],ready=True,sampled_ts=time.time()))
    def forbidden(*a,**kw):pytest.fail('current shell started image/OCR worker')
    win=NS(hwnd=123,width=64,height=48);image=np.zeros((48,64,3),np.uint8)
    monkeypatch.setattr(mon,'ensure_frame',lambda _:NS(grab=lambda _:image,to_window=lambda:win))
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**kw:image)
    mon.tick(win) if full else mon.tick_lean(win)
    for worker in threads:worker.join(2)
    assert threads==[] and not hasattr(mon,'_menu_nav_line') and mon.last_ms.mmml_view is None
