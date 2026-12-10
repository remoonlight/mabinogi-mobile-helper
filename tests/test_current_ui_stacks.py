import json,struct,time
from pathlib import Path

import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import ui_stack as mod
from mm_assist.memory.readers.living_skill_ui import _Objects


def arena(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/current_ui_stacks_20261207.json').read_text('utf8'))
    data={}
    for field in source['memory_fields']:
        for index,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+index
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):
        data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(mod,'resolve_klass',lambda *a:source['klass'])
    monkeypatch.setattr(mod,'read_identity',lambda *a:source['process_identity'])
    reader=mod.Il2CppUiStackReader();reader._h=1;reader._ga=1;reader._pid=source['process_identity']['pid']
    monkeypatch.setattr(reader,'_ensure',lambda:True)
    monkeypatch.setattr(reader,'_players_for_read',lambda *a,**kw:([],0))
    monkeypatch.setattr(reader,'_active_map_listener',lambda *a:None)
    monkeypatch.setattr(mod.threading,'Thread',lambda *a,**kw:pytest.fail('current stacks must not launch heap discovery'))
    objects=_Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10))
    return reader,source,objects,put,data


def test_recorded_singleton_reads_all_eight_owned_stacks_without_heap_discovery(monkeypatch):
    reader,source,*_=arena(monkeypatch)
    result=reader.read(force=True)
    assert result.ready and result.names==['TutorialTooltipUIState']
    assert reader._state_stacks==[row['stack'] for row in source['stacks']]
    assert not result.empty_confirmed


@pytest.mark.parametrize('change',['singleton','service','missing_layer','duplicate_layer','foreign_stack',
    'api_stack','api_layer','removed_entry','list_bound','invalid_active','state_version','root_recheck'])
def test_unowned_incomplete_or_changing_stacks_never_reuse_previous_ready_page(monkeypatch,change):
    reader,source,o,put,data=arena(monkeypatch)
    assert reader.read(force=True).ready
    table=source['table'];entries=o.link(table,'_entries');entry=entries+0x20
    layout=o.fields(o.ptr(o.ptr(entries)+0x40));last=source['stacks'][-2]
    states=o.link(last['stack'],'stateList');original=process.read_mem
    if change=='singleton':put(o.ptr(source['klass']+0xb8),'<Q',0)
    elif change=='service':put(o.field(source['root'],'<UIStateService>k__BackingField'),'<Q',source['group'])
    elif change=='missing_layer':put(o.field(table,'_count'),'<i',7)
    elif change=='duplicate_layer':put(entry+24+layout['key']-16,'<i',0)
    elif change=='foreign_stack':put(entry+layout['value']-16,'<Q',source['root'])
    elif change=='api_stack':put(o.field(source['apis'][0]['object'],'stack'),'<Q',last['stack'])
    elif change=='api_layer':put(o.field(source['apis'][0]['object'],'stackType'),'<i',7)
    elif change=='removed_entry':put(o.field(table,'_freeCount'),'<i',1)
    elif change=='list_bound':put(o.field(states,'_size'),'<i',129)
    elif change=='invalid_active':put(source['stacks'][1]['states'][0]['object']+0x10,'<B',2)
    else:
        target=(o.field(states,'_version') if change=='state_version' else o.field(source['root'],'<UIStateService>k__BackingField'))
        replacement=o.integer(target)+1 if change=='state_version' else 0
        visits=[0]
        def changing(handle,address,size):
            value=original(handle,address,size)
            if value is not None and address<=target<address+size:
                visits[0]+=1
                if visits[0]==2:put(target,'<i' if change=='state_version' else '<Q',replacement)
            return original(handle,address,size)
        monkeypatch.setattr(process,'read_mem',changing)
    result=reader.read(force=True)
    assert not result.ready and not result.names and not result.empty_confirmed
    assert reader._state_stacks==[]


def test_empty_stacks_require_two_fresh_complete_reads_and_do_not_reuse_old_names(monkeypatch):
    reader,source,o,put,_=arena(monkeypatch)
    assert reader.read(force=True).names==['TutorialTooltipUIState']
    states=o.link(source['stacks'][6]['stack'],'stateList');put(o.field(states,'_size'),'<i',0)
    first=reader.read(force=True);second=reader.read(force=True)
    assert not first.ready and not first.names and not first.empty_confirmed
    assert second.ready and second.names==[] and second.empty_confirmed
    put(o.field(states,'_size'),'<i',1)
    third=reader.read(force=True)
    assert third.ready and third.names==['TutorialTooltipUIState'] and not third.empty_confirmed


def test_current_stack_names_keep_active_only_and_skip_configuration(monkeypatch):
    reader,source,o,put,_=arena(monkeypatch)
    put(source['stacks'][1]['states'][0]['object']+0x10,'<B',1)
    assert reader.read(force=True).names==['CampfireUIState','TutorialTooltipUIState']
    reader._skip={'CampfireUIState'}
    assert reader.read(force=True).names==['TutorialTooltipUIState']


def test_expired_current_stack_read_never_publishes_a_fact(monkeypatch):
    reader,*_=arena(monkeypatch)
    original=process.MemorySnapshot
    monkeypatch.setattr(process,'MemorySnapshot',lambda h,**kw:original(h,deadline=time.perf_counter()-1))
    result=reader.read(force=True)
    assert not result.ready and not result.names


def test_enum_key_padding_and_stack_operation_pause_do_not_hide_current_states(monkeypatch):
    reader,source,o,put,_=arena(monkeypatch)
    for table in (source['table'],o.link(source['group'],'apiTable')):
        entries=o.link(table,'_entries');layout=o.fields(o.ptr(o.ptr(entries)+0x40))
        put(entries+0x20+layout['key']-16+4,'<I',0xffffffff)
    stack=source['stacks'][6]['stack'];put(o.field(stack,'<IsActive>k__BackingField'),'<B',0)
    assert reader.read(force=True).names==['TutorialTooltipUIState']


@pytest.mark.parametrize('name',['ButtonCommonPopupUIState','DialogueInteractionUIState','CraftingHubUIState'])
def test_owned_state_names_and_craft_category_reach_existing_classifiers(monkeypatch,name):
    reader,source,o,put,data=arena(monkeypatch)
    state=source['stacks'][6]['states'][0]['object'];label=0x200000
    put(o.ptr(state)+0x10,'<Q',label)
    data.update({label+i:value for i,value in enumerate(name.encode().ljust(160,b'\0'))})
    if name=='CraftingHubUIState':put(state+reader._off['CraftingHubUIState.CategoryType'],'<i',2)
    result=reader.read(force=True)
    assert result.ready and result.names==[name]
    if name=='CraftingHubUIState':assert result.craft_category==2
    elif name=='ButtonCommonPopupUIState':assert mod.stack_common_popup(result.names)
    else:assert mod.stack_dlg(result.names)
