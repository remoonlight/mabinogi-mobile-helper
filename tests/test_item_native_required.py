import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.perception import item_sense as sense


def fact(name):
    return json.loads((Path(__file__).parent/f'fixtures/living_skill/{name}.json').read_text('utf8'))['fact']


@pytest.fixture
def no_images(monkeypatch):
    def forbidden(*a,**kw):pytest.fail('native item locator requested image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    for name in ('match_template',):
        if hasattr(sense,name):monkeypatch.setattr(sense,name,forbidden)


@pytest.mark.parametrize('api,kwargs',[
    ('locate_skill_item',dict(skill_id='mine',name='完整的煤炭礦脈')),
    ('locate_find_nearby',{}),
])
def test_missing_native_item_fact_never_uses_pixels(no_images,api,kwargs):
    result=getattr(sense,api)(np.zeros((1440,1920,3),np.uint8),**kwargs)
    assert not result['ok'] and result['error']=='memory_unavailable'
    assert 'click_client' not in result


@pytest.mark.parametrize('sid',['daily','woodcut','mine','herb','shear','harvest','hoe','insect'])
def test_recorded_skill_rows_retain_exact_native_name_geometry_and_permissions(no_images,sid):
    native=fact(sid);frame=np.zeros((1440,1920,3),np.uint8)
    for name,button in native['buttons'].items():
        hit=sense.locate_skill_item(frame,skill_id=sid,name=name,memory_view=native)
        assert hit['ok']==button['usable']
        if hit['ok']:
            x,y,w,h=button['rect']
            assert hit['src']=='memory' and hit['click_client']==[round(x+w/2),round(y+h/2)]
    missing=copy.deepcopy(native);missing['skill_id']='foreign'
    hit=sense.locate_skill_item(frame,skill_id=sid,name=next(iter(native['buttons'])),memory_view=missing)
    assert not hit['ok'] and 'click_client' not in hit


@pytest.mark.parametrize('name',['insect_card_buttons','hoe_card_buttons'])
def test_recorded_nearby_button_uses_native_geometry_without_image(no_images,name):
    native=fact(name);frame=np.zeros((1440,1920,3),np.uint8)
    hit=sense.locate_find_nearby(frame,memory_view=native)
    button=native['buttons']['尋找附近位置'];x,y,w,h=button['rect']
    assert hit['ok'] and hit['src']=='memory' and hit['click_client']==[round(x+w/2),round(y+h/2)]
    native['buttons']['尋找附近位置']['usable']=False
    hit=sense.locate_find_nearby(frame,memory_view=native)
    assert not hit['ok'] and 'click_client' not in hit


def test_missing_native_row_positions_never_runs_a_pixel_search(no_images):
    assert sense.item_list_row_positions(np.zeros((1440,1920,3),np.uint8),'mine')=={}


@pytest.mark.parametrize('valid',[True,False])
def test_default_executor_resolves_native_detail_even_with_supplied_click(no_images,monkeypatch,valid):
    from mm_assist.life_execute import skill_nearby,ui_logic
    from mm_assist.life_plan import node_inspect
    native=fact('insect_card_buttons');name=native['item_name'];clicks=[]
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **_:dict(node='gather_detail',zh='技能详情'))
    monkeypatch.setattr(ui_logic,'resolve_navigation',lambda _:
        NS(node='gather_detail:'+name,mmml_view=native if valid else None,
           stack_ready=True,stack_sampled_ts=time.time()+.001))
    def forbidden(*a,**kw):pytest.fail('executor requested legacy image detail identity')
    result=skill_nearby.execute_skill_nearby(skill_id='insect',item_name=name,output=name,
        grab=lambda:np.zeros((1440,1920,3),np.uint8),do_click=lambda *xy:clicks.append(xy) or True,
        defer_completion=True)
    assert result.status==('action_pending' if valid else 'wrong_gather_detail')
    assert len(clicks)==(1 if valid else 0)
