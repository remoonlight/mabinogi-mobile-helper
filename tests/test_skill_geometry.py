import copy
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import skill_list, skill_nearby, ui_act, ui_logic
from mm_assist.life_plan.game_stop import ClientGeometry


@pytest.mark.parametrize('sid', ['mine', 'insect'])
@pytest.mark.parametrize('size', [(1920, 1440), (1280, 960)])
def test_native_skill_samples_geometry_without_rendering(monkeypatch, sid, size):
    folder=Path(__file__).parent/'fixtures/living_skill'
    listing=json.loads((folder/(sid+'.json')).read_text('utf8'))['fact']
    name=next(iter(listing['buttons']))
    detail=json.loads((folder/'insect_card_buttons.json').read_text('utf8'))['fact']
    detail.update(skill_id=sid,item_name=name)
    clicks=[];observed=[];refreshed=[]
    win=NS(hwnd=123,width=640,height=480)
    def refresh(current):
        assert current is win
        refreshed.append(size)
        return NS(hwnd=123,width=size[0],height=size[1])
    def forbidden(*a,**k):pytest.fail('native skill requested a screenshot')
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',refresh)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',forbidden)
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_skill:'+sid,'zh':'生活技能'})
    monkeypatch.setattr(ui_logic,'wait_ui_params_refresh',lambda **k:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(skill_list.time,'sleep',lambda _:None)
    def resolve(frame):
        assert isinstance(frame,ClientGeometry) and frame.shape==(size[1],size[0])
        observed.append(frame.shape)
        native=detail if clicks else listing
        return NS(node='gather_detail:'+name if clicks else 'gather_skill:'+sid,
            stack_ready=True,stack_sampled_ts=time.time(),mmml_view=copy.deepcopy(native))
    result=skill_nearby.execute_skill_nearby(win=win,skill_id=sid,item_name=name,output=name,
        native_only=True,resolve=resolve,do_click=lambda *xy:clicks.append(xy) or True,defer_completion=True)
    assert result.status=='action_pending' and result.action_issued
    x,y,w,h=listing['buttons'][name]['rect']
    sx,sy=size[0]/1920,size[1]/1440
    assert clicks==[(round((x+w/2)*sx),round((y+h/2)*sy)),(round(770*sx),round(805*sy))]
    assert len(refreshed)==len(observed)>=3


@pytest.mark.parametrize('fault',['missing','stale','wrong_skill'])
def test_native_skill_geometry_does_not_authorize_unknown_detail(monkeypatch,fault):
    folder=Path(__file__).parent/'fixtures/living_skill'
    detail=json.loads((folder/'insect_card_buttons.json').read_text('utf8'))['fact']
    if fault=='wrong_skill':detail['skill_id']='mine'
    elif fault=='missing':detail=None
    clicks=[]
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',lambda win:NS(width=1920,height=1440))
    monkeypatch.setattr('mm_assist.platform.capture.grab_client',lambda *a,**k:pytest.fail('unexpected screenshot'))
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:光群','zh':'技能详情'})
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    result=skill_nearby.execute_skill_nearby(win=NS(hwnd=123),skill_id='insect',item_name='光群',output='光群',
        native_only=True,do_click=lambda *xy:clicks.append(xy) or True,defer_completion=True,
        resolve=lambda frame:NS(node='gather_detail:光群',stack_ready=True,
            stack_sampled_ts=time.time()-(5 if fault=='stale' else 0),mmml_view=detail))
    assert result.status=='wrong_gather_detail' and not result.action_issued and clicks==[]


def test_explicit_grab_still_supplies_native_skill_geometry(monkeypatch):
    supplied=ClientGeometry((1440,1920));reads=[]
    monkeypatch.setattr('mm_assist.platform.window.refresh_window',lambda *a:pytest.fail('custom grab refreshed window'))
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:光群','zh':'技能详情'})
    result=skill_nearby.execute_skill_nearby(win=NS(hwnd=123),skill_id='insect',item_name='光群',output='光群',
        native_only=True,grab=lambda:supplied,do_click=lambda *xy:pytest.fail('unknown detail clicked'),
        resolve=lambda frame:reads.append(frame) or NS(node='unknown',stack_ready=False),defer_completion=True)
    assert result.status=='wrong_gather_detail' and reads==[supplied]
