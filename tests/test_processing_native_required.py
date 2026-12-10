
from mm_assist.platform import match as _image_match
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan import node_inspect
from mm_assist.perception import process_sense as sense


def native_hub_view():
    import json
    from pathlib import Path
    from mm_assist.memory.readers.mmml_ui import select_buttons
    raw=json.loads((Path(__file__).parent/'fixtures/mmml_controls/hub.json').read_text('utf8'))['fact']
    native=select_buttons(raw['render']);native.update(profile='hub',identity=raw['identity'])
    return NS(mmml_view=native,ui_stack_names=['CraftingHubPopupUIInstance'],ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')


def test_captured_native_hub_identifies_page_without_a_screenshot(monkeypatch):
    def forbidden(*a,**kw):pytest.fail('native hub requested image/OCR')
    monkeypatch.setattr(_image_match, 'match_template', forbidden)
    result=node_inspect.compute_inspect(None,view=native_hub_view())
    assert result['node']=='craft_hub' and not result['node'].startswith('facility')
    assert result['source']=='stack+mem' and result['xy'] is None


@pytest.mark.parametrize('name,args,kwargs',[
    ('locate_hub_card',('metal',),{}),
    ('locate_process_button',(),{'facility':'metal','recipe':'合金鋼錠'}),
    ('locate_claim_all',(),{}),('locate_go_equip',(),{}),('locate_result_confirm',(),{}),
    ('locate_common_popup_confirm',(),{}),('detect_facility_page',(),{}),
    ('locate_process_recipe',(),{'facility':'metal','name':'合金鋼錠'}),
])
def test_processing_api_cannot_fall_back_without_native_fact(monkeypatch,name,args,kwargs):
    def forbidden(*a,**kw):pytest.fail('processing requested image/OCR fallback')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    result=getattr(sense,name)(np.zeros((1440,1920,3),np.uint8),*args,**kwargs)
    assert not result['ok'] and result['src']=='memory'
    assert 'click_client' not in result


@pytest.mark.parametrize('names',[
    ['CraftingHubPopupUIInstance','AlteringFacilityPopupUIInstance'],
    ['CraftingHubPopupUIInstance','AlteringFacilityPopupUIInstance','AlteringPanelPopupUIInstance'],
    ['CraftingHubPopupUIInstance'],
])
def test_processing_shell_without_native_fact_does_not_refine_pixels(monkeypatch,names):
    def forbidden(*a,**kw):pytest.fail('processing shell refined pixels/OCR')
    monkeypatch.setattr(_image_match, 'match_template', forbidden)
    view=NS(ui_stack_names=names,ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')
    result=node_inspect.compute_inspect(np.zeros((1440,1920,3),np.uint8),view=view)
    assert not result['node'] and result['xy'] is None


def test_native_iron_variant_uses_iron_ore_card_instead_of_ore_card():
    from test_native_recipe_page import current_view
    view=current_view('facility').mmml_view
    frame=np.zeros((1200,1600,3),np.uint8)
    hit=sense.locate_process_recipe(frame,facility='metal',name='鐵錠',variant='iron_ore',memory_view=view)
    assert hit['ok'] and hit['src']=='memory' and hit['click_client']==[892,298]
    wrong=sense.locate_process_recipe(frame,facility='metal',name='鐵錠',variant='ore',memory_view=view)
    assert not wrong['ok'] and wrong['error']=='unknown_recipe' and 'click_client' not in wrong


@pytest.mark.parametrize('change',['none','native_changed','after_stale','after_error','after_unready','foreign_stack'])
def test_native_hub_navigation_requires_independent_current_after_proof(change):
    import copy
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    native=native_hub_view().mmml_view
    before=UiStackSnap(names=['CraftingHubPopupUIInstance'],ready=True,sampled_ts=time.time())
    after=copy.deepcopy(before)
    if change=='after_stale':after.sampled_ts-=10
    elif change=='after_error':after.error='stack_read_reused'
    elif change=='after_unready':after.ready=False
    elif change=='foreign_stack':after.names.append('UnknownPopup')
    other=copy.deepcopy(native)
    if change=='native_changed':other['identity'][0]+=8
    snaps=iter([before,after]);facts=iter([native,other])
    reader=NS(_h=1,read=lambda **_:next(snaps),read_mmml_ui=lambda _:next(facts))
    result=resolve_navigation(np.zeros((1200,1600,3),np.uint8),reader=reader)
    assert result.node==('craft_hub' if change=='none' else 'unknown')
    if change=='none':assert result.source=='direct+mem' and result.mmml_view==native
