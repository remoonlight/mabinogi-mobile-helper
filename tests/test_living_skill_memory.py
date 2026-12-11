import copy
import base64
import json
import struct
import time
import zlib
from pathlib import Path

import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import living_skill_ui as mod,ui_stack


def arena(monkeypatch,sid='mine'):
    name='fishing_current_20261211' if sid=='fish' else sid
    source=json.loads((Path(__file__).parent/f'fixtures/living_skill/{name}.json').read_text(encoding='utf8'))
    pages={int(a):zlib.decompress(base64.b64decode(raw)) for a,raw in source.get('memory_pages_zlib_base64',{}).items()}
    data={}
    for field in source.get('memory_fields',[]):
        for index,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+index
            assert address not in data or data[address]==value
            data[address]=value
    def read(h,address,size):
        def byte(a):return data[a] if a in data else pages[a-a%4096][a%4096]
        try:return bytes(byte(address+i) for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):
        data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(mod,'resolve_klass',lambda *a:source['uiapi_klass'])
    objects=mod._Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10))
    return source,objects,put,read


@pytest.mark.parametrize('sid',['daily','woodcut','mine','herb','shear','harvest','hoe','insect','fish'])
def test_recorded_skill_pages_preserve_exact_models_and_visible_controls(monkeypatch,sid):
    source,*_=arena(monkeypatch,sid);diag={}
    result=mod.read_living_skill(1,1,1,1920,1440,budget_s=2,diagnostics=diag)
    assert result==source['fact'] and not diag
    assert len({name for name in result['buttons'] if name!='關閉'})==4


def test_menu_scan_skill_labels_all_have_registered_native_readers():
    from mm_assist.life_plan.node_inspect import LIFE_GRID_GATHER
    assert mod.SKILL_NAMES=={sid:name for name,sid in LIFE_GRID_GATHER}


@pytest.mark.parametrize('sid',['daily_card','mine_card'])
def test_recorded_skill_card_binds_sheet_id_to_current_model_and_visible_title(monkeypatch,sid):
    source,*_=arena(monkeypatch,sid)
    assert mod.read_living_skill(1,1,1,1920,1440,budget_s=2)==source['fact']


@pytest.mark.parametrize('sid',['insect_card_buttons','hoe_card_buttons'])
def test_recorded_skill_cards_expose_bound_nearby_button_with_flat_depth(monkeypatch,sid):
    source,*_=arena(monkeypatch,sid)
    result=mod.read_living_skill(1,1,1,1920,1440,budget_s=2)
    assert result==source['fact']


def test_non_maskable_graphic_never_depends_on_adjacent_object_clip_bytes(monkeypatch):
    source,o,put,_=arena(monkeypatch,'hoe_card_buttons')
    put(source['geometry']['graphic']+0xd4,'<B',255)
    assert mod.read_living_skill(1,1,1,1920,1440,budget_s=2)==source['fact']


@pytest.mark.parametrize('change',['disabled','not_interactable','cannot_execute','ray_binding','caption_hidden','zero_width','dirty'])
def test_nearby_button_state_and_geometry_are_independent_of_card_title(monkeypatch,change):
    source,o,put,_=arena(monkeypatch,'insect_card_buttons')
    button=source['geometry']['control'];graphic=source['geometry']['graphic']
    if change=='disabled':put(o.field(button,'enabled'),'<B',0)
    elif change=='not_interactable':put(o.field(button,'interactable'),'<B',0)
    elif change=='cannot_execute':put(o.field(button,'canExecuteNullable'),'<BB',1,0)
    elif change=='ray_binding':put(o.field(button,'<RaycastTarget>k__BackingField'),'<Q',0)
    elif change=='caption_hidden':
        raw=o.ptr(o.link(button,'uiSlot')+0x28);elements=o.link(raw,'Elements')
        for i in range(o.integer(elements+0x18)):
            target=o.link(o.ptr(elements+0x20+8*i),'Target')
            if o.name(target)=='UIText':put(o.ptr(target+0x10)+0x39,'<B',0)
    else:
        native=o.ptr(source['geometry']['rect_transform']+0x10)
        if change=='dirty':put(native+0xf1,'<B',1)
        else:put(native+0xb8+8,'<f',0)
    result=mod.read_living_skill(1,1,1,1920,1440,budget_s=2)
    assert result['item_name']=='光群'
    hit=result['buttons'].get('尋找附近位置')
    if change in {'disabled','not_interactable','cannot_execute'}:assert hit and not hit['usable']
    else:assert hit is None or not hit['present']


@pytest.mark.parametrize('change',['wrong_id','wrong_info_type','context','closing','motion',
    'inactive_title','duplicate_id','title','layout_owner','fore_index'])
def test_unrelated_or_unready_card_cannot_publish_a_material_name(monkeypatch,change):
    source,o,put,read=arena(monkeypatch,'daily_card')
    _,living,detail,control,info,text,data=source['fact']['identity']
    ui=o.link(living,'ui');proxies=o.link(o.link(ui,'itemProxyHelper'),'itemProxies')
    second=o.link(o.link(o.ptr(o.link(proxies,'_items')+0x28),'modelElement'),'<CurrentData>k__BackingField')
    if change=='wrong_id':put(o.field(info,'GatherableSheetId'),'<I',0)
    elif change=='wrong_info_type':put(info,'<Q',o.ptr(ui))
    elif change=='context':put(o.field(o.link(detail,'cardContext'),'<CardInfo>k__BackingField'),'<Q',0)
    elif change=='closing':put(o.field(detail,'isClosing'),'<B',1)
    elif change=='motion':put(o.field(detail,'isMotioning'),'<B',1)
    elif change=='inactive_title':put(o.ptr(text+0x10)+0x39,'<B',0)
    elif change=='duplicate_id':put(o.field(second,'GatherableSheetId')+4,'<i',o.integer(o.field(info,'GatherableSheetId')))
    elif change=='title':put(text+0xe0,'<Q',o.link(second,'Name'))
    elif change=='layout_owner':put(o.field(control,'uiSlot'),'<Q',0)
    else:put(o.field(control,'foreIndex'),'<i',2)
    assert mod.read_living_skill(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('change',['hidden_header','hidden_panel','moving_panel','dirty_layout',
    'destroyed_proxy','dirty_model','wrong_data_type','foreign_row','wrong_text','short_array',
    'duplicate_model','unknown_boolean','empty_name','field_owner','dirty_rect','pending_job'])
def test_unready_or_unrelated_collection_never_publishes_native_buttons(monkeypatch,change):
    source,o,put,read=arena(monkeypatch);ui=source['fact']['identity'][2]
    panel=o.link(ui,'panelControl');slot=o.link(ui,'uiSlot');header=o.link(slot,'<Title>k__BackingField')
    helper=o.link(ui,'itemProxyHelper');proxies=o.link(helper,'itemProxies');array=o.link(proxies,'_items')
    proxy=o.ptr(array+0x20);model=o.link(proxy,'modelElement');data=o.link(model,'<CurrentData>k__BackingField')
    collection=o.link(ui,'collectionControl');alignment=o.link(collection,'alignmentModule')
    entry=o.dictionary(o.link(alignment,'collectionEntries'))[0][1]
    table=o.link(entry,'modelToControlTable');mapping=o.dictionary(o.link(table,'table'))[0][1]
    wrapper=o.link(mapping,'ControlWrapper');control=o.link(wrapper,'control');root=o.link(wrapper,'rootTransform')
    text=o.link(o.link(control,'uiSlot'),'<Title>k__BackingField')
    if change=='hidden_header':put(o.ptr(header+0x10)+0x39,'<B',0)
    elif change=='hidden_panel':put(o.field(panel,'<State>k__BackingField'),'<i',0)
    elif change=='moving_panel':put(o.field(panel,'<NormalizedPanelPosition>k__BackingField'),'<f',.5)
    elif change=='dirty_layout':put(o.field(alignment,'needLayoutUpdate'),'<B',1)
    elif change=='destroyed_proxy':put(o.field(proxy,'<IsDestroyed>k__BackingField'),'<B',1)
    elif change=='dirty_model':put(o.field(model,'isDirty'),'<B',1)
    elif change=='wrong_data_type':put(data,'<Q',o.ptr(ui))
    elif change=='foreign_row':put(o.field(control,'data'),'<Q',ui)
    elif change=='wrong_text':put(text+0xe0,'<Q',o.ptr(header+0xe0))
    elif change=='short_array':put(array+0x18,'<i',0)
    elif change=='duplicate_model':put(o.field(o.ptr(array+0x28),'modelElement'),'<Q',model)
    elif change=='unknown_boolean':put(o.field(data,'IsUnlocked'),'<B',2)
    elif change=='empty_name':put(o.link(data,'Name')+0x10,'<i',0)
    elif change=='field_owner':put(o.ptr(o.ptr(ui)+0x80)+16,'<Q',0)
    elif change=='dirty_rect':put(o.ptr(root+0x10)+0xf1,'<B',1)
    else:put(o.ptr(o.ptr(root+0x10)+0x38),'<Q',1)
    assert mod.read_living_skill(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('change',['locked','inactive','outside'])
def test_known_unavailable_row_does_not_become_a_click_target(monkeypatch,change):
    source,o,put,read=arena(monkeypatch);ui=source['fact']['identity'][2]
    collection=o.link(ui,'collectionControl');alignment=o.link(collection,'alignmentModule')
    entry=o.dictionary(o.link(alignment,'collectionEntries'))[0][1]
    table=o.link(entry,'modelToControlTable');model,mapping=o.dictionary(o.link(table,'table'))[0]
    wrapper=o.link(mapping,'ControlWrapper');control=o.link(wrapper,'control');data=o.link(control,'data')
    label=o.text(o.link(data,'Name'))
    if change=='locked':put(o.field(data,'IsUnlocked'),'<B',0)
    elif change=='inactive':
        text=o.link(o.link(control,'uiSlot'),'<Title>k__BackingField');put(o.ptr(text+0x10)+0x39,'<B',0)
    else:put(o.ptr(o.link(wrapper,'rootTransform')+0x10)+0xb8,'<f',-2000)
    result=mod.read_living_skill(1,1,1,1920,1440,budget_s=2)
    assert result and label in result['models']
    assert label not in result['buttons'] if change=='outside' else result['buttons'][label]['usable'] is False


def test_changed_used_bytes_are_rejected_during_final_recheck(monkeypatch):
    source,o,put,read=arena(monkeypatch);ui=source['fact']['identity'][2]
    address=o.field(o.link(ui,'panelControl'),'<State>k__BackingField');seen=0
    def racing(h,start,size):
        nonlocal seen
        value=read(h,start,size)
        if value is not None and start<=address<start+size:
            seen+=1
            if seen>1:
                value=bytearray(value);value[address-start]^=1;return bytes(value)
        return value
    monkeypatch.setattr(process,'read_mem',racing)
    assert mod.read_living_skill(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('change',['none','old_build','identity','binding','selection'])
def test_skill_reader_uses_shared_process_provenance_gate(monkeypatch,change):
    source=json.loads((Path(__file__).parent/'fixtures/living_skill/mine.json').read_text(encoding='utf8'))
    identity=copy.deepcopy(source['identity']);state={'identity':identity,'pid':identity['pid']}
    if change=='old_build':state['identity']={**identity,'build_id':'old'}
    reader=ui_stack.Il2CppUiStackReader();reader._h,reader._pid,reader._ga=1,identity['pid'],2
    calls=[]
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:state['identity'])
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:state['pid'])
    def read(*a,**k):
        calls.append(True)
        if change=='identity':state['identity']={**identity,'birth':identity['birth']+1}
        elif change=='binding':reader._ga=3
        elif change=='selection':state['pid']+=1
        return source['fact']
    monkeypatch.setattr(mod,'read_living_skill',read)
    result=reader.read_skill_ui(1920,1440)
    if change=='none':assert result['process_identity']==identity and result['skill_id']=='mine'
    else:assert result is None
    assert bool(calls) is (change!='old_build')
