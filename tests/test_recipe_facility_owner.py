import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects


@pytest.fixture
def recipe_memory(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/recipe_parent_medicine_20261210.json').read_bytes())
    data={}
    for row in source['snapshot_checked'][0]:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(facility_ui,'read_mem',read)
    semantic=int(facility_ui._config()['semantic_model']['typeinfo_rva'],0)
    monkeypatch.setattr(facility_ui,'resolve_klass',lambda h,ga,rva:
        source['semantic_classes'][0] if rva==semantic else source['models'][0]['uiapi_klass'])
    off={k:int(v,0) for k,v in facility_ui._config()['offsets'].items()}
    objects=_Objects(process.MemorySnapshot(1,deadline=float('inf'),reader=read))
    table=objects.link(source['fact']['identity'][2],'xvalueObjects')
    count=struct.unpack('<I',read(1,table+off['Dict.count'],4))[0]
    keys=struct.unpack('<Q',read(1,table+off['Dict.keys'],8))[0]
    values=struct.unpack('<Q',read(1,table+off['Dict.values'],8))[0]
    field=source['models'][0]['attributes']['facilityText']
    index=list(struct.iter_unpack('<II',read(1,keys+off['Array.data'],count*8))).index((source['models'][0]['ui_data_id'],field['name_id']))
    text=struct.unpack('<Q',read(1,values+off['Array.data']+index*8,8))[0]
    descriptor=struct.pack('<iBBHi',field['name_id'],field['type'],field['aux_high'],field['aux_low'],field['i32'])
    positions={row['address']+bytes.fromhex(row['hex']).index(descriptor) for row in source['snapshot_checked'][0] if descriptor in bytes.fromhex(row['hex'])}
    attribute,=positions
    current=source['models'][0]['strings']['facilityText'].encode('utf-16-le')
    rendered,=[row['address'] for row in source['snapshot_checked'][0] if row['address']!=text+0x14 and bytes.fromhex(row['hex'])==current]
    def write(address,raw):
        for i,value in enumerate(raw):data[address+i]=value
    def observe():return facility_ui.read_active_facility(1,1,1,_profile='recipe',budget_s=2)
    return SimpleNamespace(source=source,data=data,read=read,write=write,text=text,rendered=rendered,attribute=attribute,observe=observe)


def test_current_wood_recipe_keeps_its_own_facility_over_medicine_parent(recipe_memory):
    m=recipe_memory
    assert m.source['before']['process_identity']==m.source['after']['process_identity']
    assert m.source['models'][0]['parent_facility_types']==[4]
    assert m.source['models'][0]['instance_fields']['alteringSheetId']==m.source['models'][0]['instance_fields']['component_alteringSheetId']
    fact=m.observe()
    expected={k:v for k,v in m.source['fact'].items() if k not in {'game_pid','process_identity'}}
    expected['facility']='wood'
    assert fact==expected
    assert fact['materials']=={'木材+':3,'高級原木':15,'樹液':8}


@pytest.mark.parametrize('facility,title',facility_ui.FACILITIES.values())
def test_recipe_facility_comes_from_its_bound_model_for_each_declared_kind(recipe_memory,facility,title):
    m=recipe_memory;value=(title+'設備 Lv. 2').encode('utf-16-le')
    m.write(m.text+0x14,value);m.write(m.rendered,value)
    assert m.observe()['facility']==facility


@pytest.mark.parametrize('fault',['missing','unknown','type','aux_high','aux_low','level','separator','not_rendered','changed'])
def test_invalid_or_changed_recipe_facility_never_uses_parent_kind(recipe_memory,monkeypatch,fault):
    m=recipe_memory
    if fault=='missing':del m.data[m.text+0x14]
    elif fault in {'type','aux_high','aux_low'}:
        m.data[m.attribute+{'type':4,'aux_high':5,'aux_low':6}[fault]]=7 if fault=='type' else 1
    elif fault=='changed':
        seen=[0]
        def changing(handle,address,size):
            raw=m.read(handle,address,size)
            if raw is not None and address<=m.text+0x14<address+size:
                seen[0]+=1
                if seen[0]>1:
                    raw=bytearray(raw);raw[m.text+0x14-address]^=1;return bytes(raw)
            return raw
        monkeypatch.setattr(facility_ui,'read_mem',changing)
    else:
        value={'unknown':'未知加工設備 Lv. 2','level':'木材加工設備 Lv. ?','separator':'木材加工工具 Lv. 2','not_rendered':'布料加工設備 Lv. 2'}[fault]
        m.write(m.text+0x14,value.encode('utf-16-le'))
    assert m.observe() is None


def test_current_recipe_identity_reaches_native_navigation_and_process_locator(recipe_memory,monkeypatch):
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.perception.process_sense import locate_process_button
    m=recipe_memory;identity=m.source['before']['process_identity'];fact=m.observe()
    fact.update(game_pid=identity['pid'],process_identity=identity)
    def forbidden(*a,**kw):pytest.fail('recipe identity requested image matching')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    reader=SimpleNamespace(_h=1,read=lambda **kw:ui_stack.UiStackSnap(names=m.source['before']['names'],ready=True,sampled_ts=time.time(),process_identity=identity),read_mmml_ui=lambda *a:fact)
    where=resolve_navigation(ClientGeometry((1440,1920)),reader=reader,native_only=True)
    assert where.node=='facility:wood:高級木材' and where.source=='direct+mem'
    hit=locate_process_button(ClientGeometry((1440,1920)),facility='wood',recipe='高級木材',memory_view=where.mmml_view)
    x,y,w,h=fact['buttons']['加工']['rect'];sw,sh=fact['screen_size']
    assert hit['ok'] and hit['at_facility'] and hit['click_client']==[round((x+w/2)*1920/sw),round((y+h/2)*1440/sh)]


def test_guarded_public_reader_publishes_child_facility_with_same_process_identity(recipe_memory,monkeypatch):
    m=recipe_memory;identity=m.source['before']['process_identity']
    reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._pid=identity['pid'];reader._ga=1
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:dict(identity))
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:identity['pid'])
    fact=reader.read_mmml_ui('auto')
    assert fact['facility']=='wood' and fact['process_identity']==identity and fact['game_pid']==identity['pid']


@pytest.fixture
def parent_memory(recipe_memory):
    m=recipe_memory;off={k:int(v,0) for k,v in facility_ui._config()['offsets'].items()}
    parent=m.source['models'][0]['parent_instances'][0]
    ui,vm=[struct.unpack('<Q',m.read(1,parent+off['Facility.'+key],8))[0] for key in ['handle','vm']]
    snapshot=process.MemorySnapshot(1,deadline=float('inf'),reader=m.read)
    view=facility_ui.read_owned_mmml_render(snapshot,1,ui,vm,root_controls_only=True)
    m.parent_render=view['render'];m.parent_off=off
    return m


def test_parent_return_does_not_read_unrelated_recipe_text(parent_memory,monkeypatch):
    m=parent_memory
    text=next(e for e in m.parent_render['elements'] if e['class']=='MMMLUITextElement' and e.get('text'))
    address=text['ptr']+m.parent_off['Text.text']
    def read(handle,start,size):
        if start==address and size==8:pytest.fail('parent return read unrelated recipe text')
        return m.read(handle,start,size)
    monkeypatch.setattr(facility_ui,'read_mem',read)
    assert m.observe()['buttons']['返回']['usable'] is True


@pytest.mark.parametrize('fault',['disabled','disposed','dirty','window','event','root_size','root_dirty'])
def test_parent_return_still_requires_bound_usable_button_and_full_root(parent_memory,fault):
    m=parent_memory;off=m.parent_off;render=m.parent_render
    button=next(e for e in render['elements'] if e['ptr']==m.source['fact']['buttons']['返回']['element'])
    root=next(e for e in render['elements'] if not e['parent'])
    if fault=='disabled':m.write(button['control']+off['Control.enabled'],b'\0')
    elif fault in {'disposed','dirty'}:m.write(button['ptr']+off['Element.'+('disposed' if fault=='disposed' else 'dirty')],b'\1')
    elif fault=='window':m.write(button['ptr']+off['Element.window'],struct.pack('<Q',1))
    elif fault=='event':m.write(button['ptr']+off['Button.click_event'],struct.pack('<iI',999,999))
    elif fault=='root_size':m.write(root['ptr']+off['Element.layout'],struct.pack('<ffff',0,100,0,100))
    else:m.write(root['ptr']+off['Element.dirty'],b'\1')
    fact=m.observe()
    assert not (fact or {}).get('buttons',{}).get('返回',{}).get('usable',False)


def test_parent_return_bytes_are_rechecked_with_child_before_publication(parent_memory,monkeypatch):
    m=parent_memory;control=m.source['fact']['buttons']['返回']['control'];target=control+m.parent_off['Control.enabled'];seen=[0]
    def read(handle,address,size):
        raw=m.read(handle,address,size)
        if raw is not None and address<=target<address+size:
            seen[0]+=1
            if seen[0]>1:
                raw=bytearray(raw);raw[target-address]^=1;return bytes(raw)
        return raw
    monkeypatch.setattr(facility_ui,'read_mem',read)
    assert m.observe() is None and seen[0]>=2
