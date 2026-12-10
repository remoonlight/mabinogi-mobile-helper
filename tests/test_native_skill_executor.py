import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import skill_list,skill_nearby,ui_act,ui_logic
from mm_assist.life_plan import node_inspect
from mm_assist.perception import item_sense


def sample(sid):
    return json.loads((Path(__file__).parent/f'fixtures/living_skill/{sid}.json').read_text(encoding='utf8'))['fact']


def forbid_images(monkeypatch):
    def forbidden(*a,**k):pytest.fail('native execution called OCR/image recognition')
    for target in ('mm_assist.platform.match.match_template',):
        monkeypatch.setattr(target,forbidden)


@pytest.mark.parametrize('sid',['mine','insect'])
def test_real_skill_executor_uses_paired_native_rows_and_detail_button(monkeypatch,sid):
    listing=sample(sid)
    name=next(name for name in item_sense.items_for_skill(sid) if name in listing['buttons'])
    card=sample('insect_card_buttons');card.update(skill_id=sid,item_name=name)
    forbid_images(monkeypatch)
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_skill:'+sid,'zh':'生活技能'})
    monkeypatch.setattr(ui_logic,'wait_ui_params_refresh',lambda **k:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(skill_list.time,'sleep',lambda _:None)
    clicks=[];reads=[]
    def resolve(frame):
        native=listing if not clicks else card
        node='gather_skill:'+sid if not clicks else 'gather_detail:'+name
        reads.append(node)
        return NS(node=node,stack_ready=True,stack_sampled_ts=time.time(),mmml_view=copy.deepcopy(native))
    result=skill_nearby.execute_skill_nearby(skill_id=sid,item_name=name,output=name,
        grab=lambda:np.zeros((1440,1920,3),np.uint8),resolve=resolve,
        do_click=lambda x,y:clicks.append((x,y)) or True,defer_completion=True)
    assert result.status=='action_pending' and result.action_issued
    x,y,w,h=listing['buttons'][name]['rect']
    assert clicks==[(round(x+w/2),round(y+h/2)),(770,805)]
    assert reads.count('gather_skill:'+sid)>=2 and reads[-1]=='gather_detail:'+name


def test_native_row_positions_do_not_use_templates_and_match_current_rectangles(monkeypatch):
    forbid_images(monkeypatch)
    listing=sample('mine')
    positions=item_sense.item_list_row_positions(np.zeros((1440,1920,3),np.uint8),'mine',memory_view=listing)
    assert positions=={'礦脈':938,'鐵礦脈':1082,'冰':1226,'煤炭礦脈':1370}
    listing['buttons']['礦脈']['usable']=False
    assert '礦脈' not in item_sense.item_list_row_positions(np.zeros((1440,1920,3),np.uint8),'mine',memory_view=listing)


@pytest.mark.parametrize('change',['disabled','wrong_skill','wrong_profile','outside'])
def test_invalid_native_detail_button_never_falls_back_to_ocr(monkeypatch,change):
    forbid_images(monkeypatch)
    card=sample('insect_card_buttons')
    if change=='disabled':card['buttons']['尋找附近位置']['usable']=False
    elif change=='wrong_skill':card['profile']='skill'
    elif change=='wrong_profile':card['profile']='recipe'
    else:card['buttons']['尋找附近位置']['rect'][1]=2000
    result=item_sense.locate_find_nearby(np.zeros((1440,1920,3),np.uint8),memory_view=card)
    assert not result['ok']


def test_native_scroll_uses_current_rows_for_each_independent_validation(monkeypatch):
    forbid_images(monkeypatch)
    listing=sample('mine');state=[0];drags=[];captures=[];clock=[1000.]
    shifted=copy.deepcopy(listing)
    shifted['buttons']={name:copy.deepcopy(value) for name,value in
        zip(listing['models'][4:],listing['buttons'].values())}
    monkeypatch.setattr(skill_list.time,'time',lambda:clock[0])
    monkeypatch.setattr(skill_list,'operation_monotonic',lambda:clock[0])
    def sleep(dt):clock[0]+=dt
    def grab():
        clock[0]+=.01;captures.append(state[0])
        return np.zeros((1440,1920,3),np.uint8)
    def validate(frame,started):return NS(mmml_view=copy.deepcopy(shifted if state[0] else listing))
    def drag(*a):drags.append(a);state[0]=1;return True
    _,hit,error=skill_list.seek_item(grab(),None,skill_id='mine',name='銅礦脈',
        captured_at=clock[0],grab=grab,validate=validate,drag=drag,sleep=sleep)
    assert error is None and hit['ok'] and len(drags)==1
    assert captures.count(0)>=2 and captures.count(1)>=2 and not skill_list._pending


@pytest.mark.parametrize('change',['wrong_item','wrong_skill','disabled','stale','unready'])
def test_current_native_detail_rejects_wrong_or_unavailable_action(monkeypatch,change):
    forbid_images(monkeypatch)
    card=sample('insect_card_buttons')
    if change=='wrong_item':card['item_name']='雪原光群'
    elif change=='wrong_skill':card['skill_id']='mine'
    elif change=='disabled':card['buttons']['尋找附近位置']['usable']=False
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:光群','zh':'技能详情'})
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_logic,'skip_wait_ui_params',lambda:True)
    result=skill_nearby.execute_skill_nearby(skill_id='insect',item_name='光群',output='光群',
        grab=lambda:np.zeros((1440,1920,3),np.uint8),
        resolve=lambda f:NS(node='gather_detail:'+card['item_name'],stack_ready=change!='unready',
            stack_sampled_ts=time.time()-(5 if change=='stale' else 0),mmml_view=card),
        do_click=lambda *a:pytest.fail('unavailable native action dispatched'),defer_completion=True)
    assert not result.action_issued and result.status in {'wrong_gather_detail','寻找附近位置'}


def test_card_without_native_button_geometry_never_uses_registered_image_path(monkeypatch):
    card=sample('insect_card_buttons');card['buttons']={}
    frame=np.zeros((1440,1920,3),np.uint8)
    forbid_images(monkeypatch)
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:光群','zh':'技能详情'})
    monkeypatch.setattr(ui_logic,'wait_ui_params_refresh',lambda **k:True)
    monkeypatch.setattr(ui_logic,'skip_wait_ui_params',lambda:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    clicks=[]
    result=skill_nearby.execute_skill_nearby(skill_id='insect',item_name='光群',output='光群',grab=lambda:frame,
        resolve=lambda f:NS(node='gather_detail:光群',stack_ready=True,stack_sampled_ts=time.time(),mmml_view=card),
        do_click=lambda *a:clicks.append(a) or True,defer_completion=True)
    assert not result.action_issued and not clicks
