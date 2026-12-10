from native_geometry import fixture_sha256
import copy, json
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from mm_assist.life_execute import insect_obtain as flow,ui_act
from mm_assist.life_plan import live_test
from mm_assist.memory.readers.mmml_ui import select_buttons
from mm_assist.perception import insect_obtain_sense as sense
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests

FOLDER=Path(__file__).parent/'fixtures/mmml_controls'


def fact(name):return json.loads((FOLDER/(name+'.json')).read_text('utf8'))['fact']


def synthetic_items_view():
    view=copy.deepcopy(fact('craft_scrolled'))
    for label in sense.POTIONS.values():
        view['buttons'][label]={'present':True,'usable':True,'rect':[1000,600,240,60]}
    return view


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    flow.reset_insect_visits_for_tests();reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    def forbidden(*a,**kw):pytest.fail('native crafting entry called image/OCR or unrelated navigation')
    for name in ('phase','locate','material_xy'):monkeypatch.setattr(sense,name,forbidden)
    monkeypatch.setattr(ui_act,'prepare_to',forbidden)
    yield
    flow.reset_insect_visits_for_tests();reset_stage_gates_for_tests()


def run(views,nodes,*,mat='獨角仙',entry_only=False):
    frame=np.zeros((1440,1920,3),np.uint8);clock=[1000.];state=[0];clicks=[]
    def click(*xy):
        clicks.append(xy);state[0]=min(state[0]+1,len(views)-1);return True
    def resolve(image):return NS(node=nodes[state[0]],mmml_view=views[state[0]],stack_ready=True,stack_sampled_ts=clock[0]+.001)
    def sleep(seconds):clock[0]+=seconds
    result=flow.execute_insect_obtain(mat=mat,grab=lambda:frame,do_click=click,resolve=resolve,
        now_fn=lambda:clock[0],sleep_fn=sleep,entry_only=entry_only,recipe_only=not entry_only)
    return result,clicks


def test_actual_make_card_geometry_reaches_items_without_pixels():
    view=fact('hub_make');parsed=select_buttons(view['render'])
    assert parsed['buttons']['道具']==view['buttons']['道具']
    result,clicks=run([view,synthetic_items_view()],['craft_make','craft_items'],entry_only=True)
    assert result.ok and result.status=='page_matched' and clicks==[(418,1016)]


@pytest.mark.parametrize('mat,recipe',[('獨角仙','craft_recipe'),('滴答螢火蟲','firefly_recipe')])
def test_synthetic_named_rows_reach_recorded_recipe_without_pixels(mat,recipe):
    result,clicks=run([synthetic_items_view(),fact(recipe)],['craft_items','craft_item_recipe'],mat=mat)
    assert result.ok and result.status=='page_matched' and clicks==[(1344,756)]
    assert not result.action_issued and not flow._source_after


@pytest.mark.parametrize('node,view',[('craft_make',None),('craft_items',None),
    ('craft_items',{'profile':'hub','buttons':{}})])
def test_missing_current_craft_binding_never_uses_pixels_or_navigates(node,view):
    result,clicks=run([view],[node])
    assert result.status=='insect_native_pending' and not result.action_issued and not clicks


def test_independent_items_proof_uses_current_native_binding():
    frame=np.zeros((1440,1920,3),np.uint8)
    where=NS(node='craft_items',stack_ready=True,stack_sampled_ts=101,mmml_view=synthetic_items_view())
    assert live_test.insect_items_navigation_node(frame,where,captured_at=100)=='insect_items'
    where.mmml_view=None
    assert live_test.insect_items_navigation_node(frame,where,captured_at=100)==''


def test_unusable_native_row_does_not_scroll_or_click():
    view=synthetic_items_view();view['buttons'][sense.POTIONS['獨角仙']]['usable']=False
    result,clicks=run([view],['craft_items'])
    assert result.status=='insect_item_unavailable' and not clicks and not flow._items_scroll_after


def test_wrong_recorded_recipe_does_not_pass_or_use_pixels():
    result,clicks=run([fact('firefly_recipe')],['craft_item_recipe'])
    assert result.status=='insect_native_pending' and not clicks


def test_registered_historical_make_and_recipe_provenance():
    for name in ('hub_make','firefly_recipe'):
        data=json.loads((FOLDER/(name+'.json')).read_text('utf8'));origin=data['origin']
        source=FOLDER.parents[2]/origin['path']
        assert origin['kind']=='historical_readonly_capture_not_current_live'
        assert fixture_sha256(source)==origin['sha256']
        actual=json.loads(source.read_text('utf8'));data.pop('origin')
        assert data==actual
