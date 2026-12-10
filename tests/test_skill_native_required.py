
import copy
import json
from pathlib import Path
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import skill_list,skill_nearby,ui_act,ui_logic,ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.perception import item_sense

FOLDER=Path(__file__).parent/'fixtures/living_skill'
CARDS=json.loads((FOLDER/'native_cards_20261206.json').read_text(encoding='utf8'))


def frame():return np.zeros((1440,1920,3),np.uint8)


def view(fact,*,detail=False,stale=False):
    names=['NewProfileUIInstance','LivingSkillUIInstance']+(['DetailCardUIInstance'] if detail else [])
    return NS(mmml_view=fact,ui_stack_names=names,ui_stack_ready=True,ui_stack_error='',
              ui_stack_ts=time.time()-(5 if stale else 0))


def forbid_pixels(monkeypatch):
    def forbidden(*a,**k):pytest.fail('runtime skill recognition called pixels/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)


def command(monkeypatch,fact,*,node=None):
    expected='gather_detail:'+fact['item_name'];clicks=[]
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':expected,'zh':'技能详情'})
    monkeypatch.setattr(ui_logic,'wait_ui_params_refresh',lambda **k:True)
    monkeypatch.setattr(ui_logic,'skip_wait_ui_params',lambda:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    result=skill_nearby.execute_skill_nearby(skill_id=fact['skill_id'],item_name=fact['item_name'],
        output=fact['item_name'],grab=frame,defer_completion=True,
        resolve=lambda image:NS(node=expected if node is None else node,stack_ready=True,
            stack_sampled_ts=time.time(),mmml_view=fact),do_click=lambda *xy:clicks.append(list(xy)) or True)
    return result,clicks


@pytest.mark.parametrize('sid',tuple(CARDS))
def test_actual_skill_pages_and_executor_use_current_native_controls(monkeypatch,sid):
    forbid_pixels(monkeypatch)
    listing=json.loads((FOLDER/(sid+'.json')).read_text(encoding='utf8'))['fact']
    assert node_inspect.compute_inspect(frame(),view=view(listing))['node']=='gather_skill:'+sid
    actual=CARDS[sid];fact=copy.deepcopy(actual['fact'])
    page=node_inspect.compute_inspect(frame(),view=view(fact,detail=True))
    assert page['node']==actual['node'] and page['skill_mem']
    assert page['cost']['ocr_n']==page['cost']['tpl_n']==0
    result,clicks=command(monkeypatch,fact)
    assert result.action_issued and result.status=='action_pending' and clicks==[actual['click_client']]


@pytest.mark.parametrize('detail',[False,True])
@pytest.mark.parametrize('fault',['missing','stale','wrong_profile'])
def test_skill_stack_without_current_native_identity_is_unknown_without_pixels(monkeypatch,detail,fault):
    forbid_pixels(monkeypatch)
    fact=copy.deepcopy(CARDS['insect']['fact']) if detail else json.loads((FOLDER/'mine.json').read_text(encoding='utf8'))['fact']
    if fault=='missing':fact=None
    elif fault=='wrong_profile':fact={'profile':'recipe'}
    result=node_inspect.compute_inspect(frame(),view=view(fact,detail=detail,stale=fault=='stale'))
    assert result['node']=='' and result['cost']['ocr_n']==result['cost']['tpl_n']==0


def test_native_card_without_button_geometry_does_not_use_an_image(monkeypatch):
    forbid_pixels(monkeypatch)
    fact=copy.deepcopy(CARDS['insect']['fact']);fact['buttons']={}
    assert node_inspect.compute_inspect(frame(),view=view(fact,detail=True))['node']==''


@pytest.mark.parametrize('fact',[None,{'profile':'recipe'}])
def test_detail_executor_without_native_identity_never_uses_pixels(monkeypatch,fact):
    forbid_pixels(monkeypatch)
    target=CARDS['insect']['fact'];clicks=[]
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail:光群','zh':'技能详情'})
    monkeypatch.setattr(ui_logic,'skip_wait_ui_params',lambda:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    result=skill_nearby.execute_skill_nearby(skill_id='insect',item_name=target['item_name'],output=target['item_name'],
        grab=frame,defer_completion=True,do_click=lambda *xy:clicks.append(xy) or True,
        resolve=lambda image:NS(node='gather_detail:光群',stack_ready=True,stack_sampled_ts=time.time(),mmml_view=fact))
    assert not result.action_issued and not clicks


@pytest.mark.parametrize('fact',[None,{}, {'profile':'recipe'}])
def test_skill_navigation_edge_requires_native_controls(monkeypatch,fact):
    forbid_pixels(monkeypatch)
    assert ui_nav.locate_edge({'id':'gather_skill_item_item_info','from':'gather_skill','to':'item_info'},
        frame(),skill_id='mine',item_name='鐵礦脈',memory_view=fact) is None


def test_list_executor_rejects_image_only_navigation_identity(monkeypatch):
    forbid_pixels(monkeypatch);ticks=iter(range(0,1000,10))
    monkeypatch.setattr(skill_list,'operation_monotonic',lambda:next(ticks))
    monkeypatch.setattr(skill_list.time,'sleep',lambda _:None)
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_skill:mine','zh':'生活技能'})
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    result=skill_nearby.execute_skill_nearby(skill_id='mine',item_name='鐵礦脈',output='鐵礦石',
        grab=frame,defer_completion=True,do_click=lambda *xy:pytest.fail('native list missing'),
        resolve=lambda image:NS(node='gather_skill:mine',stack_ready=True,stack_sampled_ts=time.time(),mmml_view=None))
    assert result.status=='item_list_unknown' and not result.action_issued
