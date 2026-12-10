from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import bar_ui,controller
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.life_plan.types import PlanItem
from mm_assist.memory.readers import ui_stack
from mm_assist.platform.window import WindowInfo
from synthetic_hud_facts import install_hud


@pytest.mark.parametrize('native_only',[False,True])
def test_dispatch_refreshes_client_geometry_without_capture_and_keeps_native_observations(monkeypatch,native_only):
    install_hud(monkeypatch)
    reader=ui_stack.shared_ui_stack_reader();read=reader.read;hud=reader.read_hud_ui;stacks=[];facts=[]
    def stack(**kwargs):
        stacks.append(kwargs);return read(**kwargs)
    def fact(width,height):
        facts.append((width,height));return hud(width,height)
    reader.read=stack;reader.read_hud_ui=fact
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    item=PlanItem('p1','gather' if native_only else 'feed','当前项',gather_mode='process_mat')
    monkeypatch.setattr(controller,'get_controller',lambda:NS(current=item))
    original=WindowInfo(123,'declared resized client',10,20,1920,1440)
    sizes=iter([(1280,960),(960,720)]);refreshed=[]
    def refresh(win):
        refreshed.append(win);width,height=next(sizes)
        return WindowInfo(win.hwnd,win.title,30,40,width,height)
    def forbidden(*args,**kwargs):pytest.fail('dispatch requested image pixels')
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',refresh)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    count=2 if native_only else 4
    for size in [(1280,960),(960,720)]:
        assert bar_ui._execution_page_ready(original)
        assert facts[-count:]==[size]*count
    assert refreshed==[original,original]
    assert stacks==[{'force':True}]*(count*2)
    assert len(facts)==count*2


def test_dispatch_unavailable_geometry_does_not_observe_or_dispatch(monkeypatch):
    def forbidden(*args,**kwargs):pytest.fail('unavailable client reached recognition')
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation',forbidden)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',forbidden)
    for frame in [None,ClientGeometry((0,1440)),ClientGeometry((720,-1))]:
        monkeypatch.setattr('mm_assist.life_plan.game_stop.sample_client',lambda _,value=frame:value)
        assert bar_ui._execution_page_ready(NS(hwnd=123)) is False
