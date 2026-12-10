import copy
import struct
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import inventory_ui, living_skill_ui as mod
from mm_assist.memory.readers.ui_stack import UiStackSnap
from test_inventory_ui_memory import SyntheticInventoryMemory
from test_living_skill_memory import arena
from test_overlay_rect import arena as geometry_arena

EDGE={'id':'gather_skill_close_life_grid','from':'gather_skill','to':'life_grid'}
FRAME=NS(shape=(1440,1920,3),size=1920*1440*3)


def close_memory(monkeypatch,sid='mine'):
    source,o,put,recorded=arena(monkeypatch,sid)
    geometry,geo_put,_,transform,canvas,native,hierarchy,*_=geometry_arena()
    m=SyntheticInventoryMemory();m.next=0x40000
    for address,kind in ((transform,'RectTransform'),(canvas,'Canvas')):
        obj,_=m.obj(kind)
        geo_put(address,'<Q',struct.unpack('<Q',m.read(1,obj,8))[0])
    graphic,_=m.obj('NonDrawingGraphic');active=m.alloc()
    offsets=inventory_ui.load_config()['offsets']
    m.put(graphic+0x10,'<Q',active)
    m.put(active+offsets['NativeBehaviour.active'],'<B',1)
    m.put(graphic+offsets['Graphic.m_RaycastTarget'],'<B',1)
    m.put(graphic+offsets['Graphic.m_RectTransform'],'<Q',transform)
    m.put(graphic+offsets['Graphic.m_Canvas'],'<Q',canvas)
    raw,fields=m.obj('ButtonSlot',{'RaycastTarget':graphic,'currentState':1})
    wrapper,_=m.obj('UISlot`1');m.put(wrapper+0x28,'<Q',raw)
    ui=source['fact']['identity'][2]
    close_field=o.field(o.link(ui,'uiSlot'),'<CloseButton>k__BackingField')
    put(close_field,'<Q',wrapper)
    def read(h,address,size):
        value=geometry.reader(h,address,size)
        if value is not None:return value
        return m.read(h,address,size) if 0x40000<=address<m.next else recorded(h,address,size)
    monkeypatch.setattr(process,'read_mem',read)
    return source,m,geo_put,read,dict(close_field=close_field,put=put,wrapper=wrapper,raw=raw,
        fields=fields,graphic=graphic,active=active,offsets=offsets,native=native,hierarchy=hierarchy,
        fixture_adapter='recorded_skill_models_with_synthetic_close_binding_and_recorded_confirm_geometry')


@pytest.fixture(autouse=True)
def forbid_image_and_implicit_live_read(monkeypatch):
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('skill close image recognition'))
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('image recognition'))
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',lambda *a,**k:pytest.fail('implicit live read'))


@pytest.mark.parametrize('sid',tuple(mod.SKILL_NAMES))
def test_declared_skill_list_close_binds_raw_button_and_transform(monkeypatch,sid):
    source,*_=close_memory(monkeypatch,sid)
    view=mod.read_living_skill(1,1,1,1920,1440,budget_s=3)
    assert view['skill_id']==sid
    assert view['buttons']['關閉']['present'] and view['buttons']['關閉']['usable']
    assert view['buttons']['關閉']['rect']==pytest.approx([900,1296,120,76.8],abs=.001)
    assert {k:v for k,v in view['buttons'].items() if k!='關閉'}=={k:v for k,v in source['fact']['buttons'].items() if k!='關閉'}
    assert view['models']==source['fact']['models']
    assert ui_nav.locate_edge(EDGE,FRAME,memory_view=view)==(960,1334)
    assert ui_nav.locate_edge(EDGE,NS(shape=(720,960,3),size=960*720*3),memory_view=view)==(480,667)


@pytest.mark.parametrize('fault',['disabled','inactive','no_ray','wrong_wrapper','wrong_raw','missing',
    'dirty_geometry','pending_geometry','zero_geometry','unsupported_canvas'])
def test_unavailable_close_keeps_rows_without_image_fallback(monkeypatch,fault):
    source,m,geo_put,_,refs=close_memory(monkeypatch)
    if fault=='disabled':m.put(refs['fields']['currentState'],'<i',4)
    elif fault=='inactive':m.put(refs['active']+refs['offsets']['NativeBehaviour.active'],'<B',0)
    elif fault=='no_ray':m.put(refs['graphic']+refs['offsets']['Graphic.m_RaycastTarget'],'<B',0)
    elif fault in {'wrong_wrapper','missing'}:
        refs['put'](refs['close_field'],'<Q',refs['raw'] if fault=='wrong_wrapper' else 0)
    elif fault=='wrong_raw':m.put(refs['wrapper']+0x28,'<Q',refs['wrapper'])
    elif fault=='dirty_geometry':geo_put(refs['native']+0xf1,'<B',1)
    elif fault=='pending_geometry':geo_put(refs['hierarchy'],'<Q',1)
    elif fault=='zero_geometry':geo_put(refs['native']+0xc0,'<f',0)
    else:geo_put(0x13000+0x40,'<I',1)
    view=mod.read_living_skill(1,1,1,1920,1440,budget_s=3)
    assert view and view['models']==source['fact']['models']
    assert {k:v for k,v in view['buttons'].items() if k!='關閉'}=={k:v for k,v in source['fact']['buttons'].items() if k!='關閉'}
    assert ui_nav.locate_edge(EDGE,FRAME,memory_view=view) is None


def test_changing_close_binding_invalidates_entire_snapshot(monkeypatch):
    _,_,_,read,refs=close_memory(monkeypatch)
    seen=0
    def racing(h,address,size):
        nonlocal seen
        value=read(h,address,size);target=refs['wrapper']+0x28
        if value is not None and address<=target and target+8<=address+size:
            seen+=1
            if seen>1:
                value=bytearray(value);struct.pack_into('<Q',value,target-address,refs['raw']+8)
        return value
    monkeypatch.setattr(process,'read_mem',racing)
    assert mod.read_living_skill(1,1,1,1920,1440,budget_s=3) is None


@pytest.mark.parametrize('fault',['missing','profile','error','disabled','outside'])
def test_public_close_requires_explicit_skill_facts(monkeypatch,fault):
    close_memory(monkeypatch)
    view=mod.read_living_skill(1,1,1,1920,1440,budget_s=3)
    if fault=='missing':view=None
    elif fault=='profile':view['profile']='inventory'
    elif fault=='error':view['error']='native_pending'
    elif fault=='disabled':view['buttons']['關閉']['usable']=False
    else:view['buttons']['關閉']['rect'][0]=3000
    assert ui_nav.locate_edge(EDGE,FRAME,memory_view=view) is None


@pytest.mark.parametrize('fault',['none','changed','covered'])
def test_formal_navigation_pairs_skill_close_before_public_locator(monkeypatch,fault):
    import time
    source,*_=close_memory(monkeypatch)
    view=mod.read_living_skill(1,1,1,1920,1440,budget_s=3)
    view['process_identity']=source['identity']
    names=['NewProfileUIInstance','LivingSkillUIInstance','SizeAdjustmentSender']
    if fault=='covered':names.append('UnknownPopupUIState')
    snap=UiStackSnap(names=names,ready=True,sampled_ts=time.time(),process_identity=view['process_identity'])
    reads=[]
    def read_native(width,height):
        reads.append((width,height));fact=copy.deepcopy(view)
        if fault=='changed' and len(reads)>1:fact['buttons']['關閉']['rect'][0]+=10
        return fact
    reader=NS(_h=1,read=lambda **k:snap,read_skill_ui=read_native)
    where=ui_logic.resolve_navigation(FRAME,reader=reader,native_only=True)
    if fault=='none':
        assert where.node=='gather_skill:mine' and len(reads)==2
        assert ui_nav.locate_edge(EDGE,FRAME,memory_view=where.mmml_view)==(960,1334)
    else:
        assert where.node=='unknown' and where.mmml_view is None


@pytest.mark.parametrize('sid',['daily_card','mine_card','insect_card_buttons','hoe_card_buttons'])
def test_detail_card_does_not_publish_parent_list_close(monkeypatch,sid):
    source,*_=arena(monkeypatch,sid)
    view=mod.read_living_skill(1,1,1,1920,1440,budget_s=3)
    assert view==source['fact'] and view['profile']=='skill_detail'
    assert ui_nav.locate_edge(EDGE,FRAME,memory_view=view) is None
