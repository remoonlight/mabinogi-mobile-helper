import copy
import struct
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory import process
from mm_assist.memory.readers import item_card_ui, living_skill_ui
from mm_assist.memory.readers.ui_stack import UiStackSnap
from test_item_card_memory import arena as item_arena
from test_living_skill_memory import arena as skill_arena
from test_skill_close_native import FRAME, close_memory, forbid_image_and_implicit_live_read

SKILL_EDGE={'id':'gather_detail_close_life_grid','from':'gather_detail','to':'life_grid'}
ITEM_EDGES=[{'id':'item_info_back_inventory','from':'item_info','to':'inventory'},
            {'id':'item_info_close_gather_skill','from':'item_info','to':'gather_skill'}]


def card_memory(monkeypatch,sid='insect_card_buttons'):
    _,m,geo_put,low_read,refs=close_memory(monkeypatch)
    if sid=='sap':
        source,o,put=item_arena(monkeypatch)
        read_card=item_card_ui.read_item_card
    else:
        source,o,put,_=skill_arena(monkeypatch,sid)
        read_card=living_skill_ui.read_living_skill
    recorded=process.read_mem
    detail=source['fact']['identity'][1 if sid=='sap' else 2]
    facade=o.link(detail,'ui')
    slot,slot_fields=m.obj('DetailCardUITopSlot',{'<Button_X>k__BackingField':refs['wrapper']})
    close,close_fields=m.obj('CloseButtonControl',{'uiSlot':refs['wrapper']})
    top,top_fields=m.obj('DetailCardUITopControl',{'uiSlot':slot,'closeButtonControl':close})
    top_field=o.field(facade,'topControl');slot_field=o.field(detail,'topSlot')
    put(top_field,'<Q',top);put(slot_field,'<Q',slot)
    def read(h,address,size):
        return low_read(h,address,size) if address<0x1000000 else recorded(h,address,size)
    monkeypatch.setattr(process,'read_mem',read)
    refs.update(detail=detail,facade=facade,top_field=top_field,slot_field=slot_field,top=top,
        top_fields=top_fields,slot=slot,slot_fields=slot_fields,close_fields=close_fields,put=put,
        fixture_adapter='recorded_card_model_with_synthetic_top_and_close_binding_and_retained_confirm_geometry')
    return source,m,geo_put,read,refs,lambda:read_card(1,1,1,1920,1440,budget_s=3)


@pytest.mark.parametrize('sid',['daily_card','mine_card','insect_card_buttons','hoe_card_buttons','sap'])
def test_owned_card_close_reaches_public_navigation_and_status_markers(monkeypatch,sid):
    source,_,_,_,_,read_card=card_memory(monkeypatch,sid)
    view=read_card()
    assert view['buttons']['關閉']['present'] and view['buttons']['關閉']['usable']
    assert view['buttons']['關閉']['rect']==pytest.approx([900,1296,120,76.8],abs=.001)
    assert {k:v for k,v in view.items() if k!='buttons'}=={k:v for k,v in source['fact'].items() if k!='buttons'}
    assert {k:v for k,v in view['buttons'].items() if k!='關閉'}==source['fact']['buttons']
    for edge in ITEM_EDGES if sid=='sap' else [SKILL_EDGE]:
        assert ui_nav.locate_edge(edge,FRAME,memory_view=view)==(960,1334)
        assert ui_nav.locate_edge(edge,NS(shape=(720,960,3),size=960*720*3),memory_view=view)==(480,667)
    node=('item_info:' if sid=='sap' else 'gather_detail:')+view['item_name']
    assert node_inspect.locate_spot(node,'右上 X',FRAME,memory_view=view)==(960,1334)


@pytest.mark.parametrize('sid,fault',[
    (sid,fault) for sid in ('insect_card_buttons','sap') for fault in (
        'missing_top','wrong_top_type','top_slot_binding','close_slot_binding','wrong_wrapper',
        'wrong_raw','disabled','inactive','no_ray','dirty_geometry','pending_geometry','zero_geometry')
    if sid=='insect_card_buttons' or fault=='missing_top'
])
@pytest.mark.independent_dimensions('12种共享卡片关闭故障取技能卡；物品卡只保留missing_top验证接线，其独有模型测试另存')
def test_unbound_or_unavailable_card_close_preserves_material_controls(monkeypatch,sid,fault):
    source,m,geo_put,_,refs,read_card=card_memory(monkeypatch,sid)
    if fault=='missing_top':refs['put'](refs['top_field'],'<Q',0)
    elif fault=='wrong_top_type':refs['put'](refs['top_field'],'<Q',refs['wrapper'])
    elif fault=='top_slot_binding':m.put(refs['top_fields']['uiSlot'],'<Q',refs['wrapper'])
    elif fault=='close_slot_binding':m.put(refs['close_fields']['uiSlot'],'<Q',0)
    elif fault=='wrong_wrapper':m.put(refs['slot_fields']['<Button_X>k__BackingField'],'<Q',refs['raw'])
    elif fault=='wrong_raw':m.put(refs['wrapper']+0x28,'<Q',refs['wrapper'])
    elif fault=='disabled':m.put(refs['fields']['currentState'],'<i',4)
    elif fault=='inactive':m.put(refs['active']+refs['offsets']['NativeBehaviour.active'],'<B',0)
    elif fault=='no_ray':m.put(refs['graphic']+refs['offsets']['Graphic.m_RaycastTarget'],'<B',0)
    elif fault=='dirty_geometry':geo_put(refs['native']+0xf1,'<B',1)
    elif fault=='pending_geometry':geo_put(refs['hierarchy'],'<Q',1)
    else:geo_put(refs['native']+0xc0,'<f',0)
    view=read_card()
    assert view['item_name']==source['fact']['item_name']
    assert {k:v for k,v in view['buttons'].items() if k!='關閉'}==source['fact']['buttons']
    for edge in ITEM_EDGES if sid=='sap' else [SKILL_EDGE]:
        assert ui_nav.locate_edge(edge,FRAME,memory_view=view) is None


@pytest.mark.parametrize('sid',['insect_card_buttons','sap'])
def test_changing_card_close_owner_invalidates_entire_fact(monkeypatch,sid):
    _,_,_,read,refs,read_card=card_memory(monkeypatch,sid)
    seen=0
    def racing(h,address,size):
        nonlocal seen
        value=read(h,address,size);target=refs['top_fields']['uiSlot']
        if value is not None and address<=target and target+8<=address+size:
            seen+=1
            if seen>1:
                value=bytearray(value);struct.pack_into('<Q',value,target-address,refs['slot']+8)
        return value
    monkeypatch.setattr(process,'read_mem',racing)
    assert read_card() is None


@pytest.mark.parametrize('sid',['insect_card_buttons','sap'])
@pytest.mark.parametrize('fault',['missing','wrong_profile','error','outside'])
def test_public_card_close_requires_corresponding_current_facts(monkeypatch,sid,fault):
    *_,read_card=card_memory(monkeypatch,sid);view=read_card()
    if fault=='missing':view=None
    elif fault=='wrong_profile':view['profile']='skill' if sid=='sap' else 'item_card'
    elif fault=='error':view['error']='pending'
    else:view['buttons']['關閉']['rect'][0]=3000
    for edge in ITEM_EDGES if sid=='sap' else [SKILL_EDGE]:
        assert ui_nav.locate_edge(edge,FRAME,memory_view=view) is None


@pytest.mark.parametrize('sid',['insect_card_buttons','sap'])
@pytest.mark.parametrize('fault',['none','changed','covered'])
def test_formal_current_page_pairs_card_close_before_public_locator(monkeypatch,sid,fault):
    source,*_,read_card=card_memory(monkeypatch,sid);view=read_card()
    view['process_identity']=source.get('process_identity') or source['identity']
    names=list(source['stack']) if sid=='sap' else ['NewProfileUIInstance','LivingSkillUIInstance','DetailCardUIInstance']
    if fault=='covered':names.append('UnknownPopupUIState')
    snap=UiStackSnap(names=names,ready=True,sampled_ts=time.time(),process_identity=view['process_identity'])
    reads=[]
    def read_native(*a,**k):
        reads.append(True);fact=copy.deepcopy(view)
        if fault=='changed' and len(reads)>1:fact['buttons']['關閉']['rect'][0]+=10
        return fact
    reader=NS(_h=1,read=lambda **k:snap,read_skill_ui=read_native,read_item_card_ui=read_native)
    where=ui_logic.resolve_navigation(FRAME,reader=reader,native_only=True)
    if fault=='none':
        assert where.node==('item_info:' if sid=='sap' else 'gather_detail:')+view['item_name']
        assert len(reads)==2
        for edge in ITEM_EDGES if sid=='sap' else [SKILL_EDGE]:
            assert ui_nav.locate_edge(edge,FRAME,memory_view=where.mmml_view)==(960,1334)
    else:assert where.node=='unknown' and where.mmml_view is None
