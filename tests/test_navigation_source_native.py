import time
from dataclasses import replace

import pytest

from mm_assist.life_execute import ui_act, ui_logic, ui_nav
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.safety import autofarm_gates
from test_card_close_native import card_memory, FRAME


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    ui_nav.reset_edge_memo_for_tests()
    autofarm_gates.reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_act,'stack_has_common_popup',lambda **k:False)
    monkeypatch.setattr(ui_act,'stack_has_facility_result',lambda:False)
    monkeypatch.setattr(ui_act,'inspect_is_menu',lambda:False)
    yield
    ui_nav.reset_edge_memo_for_tests()
    autofarm_gates.reset_stage_gates_for_tests()


@pytest.mark.parametrize('node,names',[
    ('item_info:樹液',('EquipmentInventoryUIInstance','DetailCardUIInstance')),
    ('obtain_method:樹液',('EquipmentInventoryUIInstance','DetailCardUIInstance','HowToGetSelectUIInstance')),
    *[(node,('CraftingHubPopupUIInstance',)) for node in
        ['craft_quick','craft_make','craft_alchemy','craft_shell']],
    ('craft_items',('CraftingHubPopupUIInstance','CraftingFacilityPopupUIInstance')),
    ('craft_item_recipe',('CraftingHubPopupUIInstance','CraftingFacilityPopupUIInstance','CraftingPanelPopupUIInstance')),
])
def test_identified_child_selects_its_own_return_before_coarse_layer(node,names):
    where=ui_logic.UiWhere(node,1,0,0,'direct+mem',
        stack_ready=True,stack_names=names)
    assert where.known
    assert ui_act._from_node(where)==ui_logic.graph_node(node)
    path=ui_nav.path_edges(ui_act._from_node(where),'main_hud')
    assert path and path[0]['from']==ui_logic.graph_node(node)
    assert path[0]['id']!='inventory_close_main_hud'


@pytest.mark.parametrize('node',['main_hud','cash_shop','ingredient_guide','item_info:樹液'])
def test_dungeon_cover_never_borrows_a_known_page_return(node):
    where=ui_logic.UiWhere(node,0,0,0,'fixture',stack_ready=True,
        stack_names=('DungeonListUIInstance','DungeonEntryUIInstance'))
    assert ui_act._from_node(where)=='overlay'


@pytest.mark.parametrize('names,menu,dlg,expected',[
    ((),1,0,'unknown'),((),0,0,'main_hud'),((),1,1,'dialog'),
    (('EquipmentInventoryUIInstance',),1,0,'inventory'),
])
def test_unknown_observation_keeps_existing_coarse_layer_behavior(names,menu,dlg,expected):
    where=ui_logic.UiWhere('unknown',menu,dlg,0,'fixture',stack_names=names)
    assert ui_act._from_node(where)==expected


@pytest.mark.parametrize('missing_close',[False,True])
def test_prepare_hud_closes_current_memory_card_before_inventory(monkeypatch,missing_close):
    source,*_,read_card=card_memory(monkeypatch,'sap')
    view=read_card()
    if missing_close:view['buttons'].pop('關閉')
    view['process_identity']=source.get('process_identity') or source['identity']
    from types import SimpleNamespace
    reader=SimpleNamespace(_h=1,read=lambda **k:UiStackSnap(
        names=list(source['stack']),ready=True,sampled_ts=time.time(),process_identity=view['process_identity']),
        read_item_card_ui=lambda *a,**k:view)
    card=ui_logic.resolve_navigation(FRAME,reader=reader,native_only=True)
    assert card.node=='item_info:樹液'
    inventory=ui_logic.UiWhere('inventory',1,0,0,'declared_parent',stack_ready=True,
        mmml_view={'profile':'inventory','screen_size':[1920,1440],
            'fixture_adapter':'declared_parent_close_for_navigation_only',
            'buttons':{'關閉':{'present':True,'usable':True,'rect':[1824,20,76,76]}}})
    hud=ui_logic.UiWhere('main_hud',0,0,0,'declared_destination',stack_ready=True)
    pages=[card,inventory,hud]
    clicks=[]
    def resolve(_):return replace(pages[min(len(clicks),2)],stack_sampled_ts=time.time())
    def click(x,y):clicks.append((x,y));return True
    def forbid(*a,**k):pytest.fail('unexpected image or OCR identification')
    monkeypatch.setattr(ui_nav,'_match',forbid)
    result=ui_act.prepare_to('main_hud',grab=lambda:FRAME,click=click,
        resolve=resolve,sleep_fn=lambda _:None,read_stp=lambda:0)
    if missing_close:
        assert not result.ok and result.status=='返回'
        assert clicks==[]
    else:
        assert result.ok and clicks==[(960,1334),(1862,58)]
