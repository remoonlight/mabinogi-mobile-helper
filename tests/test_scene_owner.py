import copy,json,struct,time
from pathlib import Path

import pytest
from mm_assist.memory import process,il2cpp
from mm_assist.memory.readers import scene,system_containers,ui_stack

SOURCE=Path(__file__).parent/'fixtures/prefab_controls/channel_owner_20261207.json'


def arena(monkeypatch,reader_type=scene.Il2CppSceneReader):
    sampled_at=time.perf_counter()
    monkeypatch.setattr(time,'perf_counter',lambda:sampled_at)
    source=json.loads(SOURCE.read_text('utf8'));data={}
    for field in source['memory_fields']:
        for index,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+index
            assert address not in data or data[address]==value
            data[address]=value
    cache={}
    def read(handle,address,size):
        try:
            key=(address,size)
            if key not in cache:cache[key]=bytes(data[address+i] for i in range(size))
            return cache[key]
        except KeyError:return None
    def ptr(address):return struct.unpack('<Q',read(1,address,8))[0]
    def put(address,fmt,*values):
        data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
        cache.clear()
    ga=source['identity']['module_base']
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(il2cpp,'read_mem',read)
    monkeypatch.setattr(ui_stack,'read_mem',read)
    for module in (scene,system_containers,ui_stack):
        monkeypatch.setattr(module,'resolve_klass',lambda h,base,rva:ptr(ga+rva))
    for name in ('scan_klass_objects','scan_klass_objects_multi'):
        monkeypatch.setattr(scene,name,lambda *a,**kw:pytest.fail('owned scene unexpectedly scanned heap'))
    reader=reader_type();reader._h=1;reader._pid=source['identity']['pid'];reader._ga=ga
    reader._owner_mode=True;reader._pause_resolve=True
    reader._klasses={name:ptr(ga+rva) for name,rva in reader._cfg['typeinfo_rva'].items()}
    return reader,source,read,put,ptr


def test_real_scene_reads_current_owned_components_without_warm_or_heap(monkeypatch):
    reader,source,*_=arena(monkeypatch)
    info=reader._read_once();expected=source['samples'][0]
    assert info.status=='ok' and info.channel_sheet_id==expected['channel'] and info.display_name==expected['name']
    assert reader._objs==expected['objects']
    hits=expected['source_hits'].copy();hits.insert(hits.index('display_name'),'channel')
    assert info.source_hits==hits
    first=copy.deepcopy(reader._objs)
    assert reader._read_once().status=='ok' and reader._objs==first


@pytest.mark.parametrize('change',['root','singular','metadata','component','snapshot'])
def test_changed_owner_never_reuses_old_scene_or_starts_heap_fallback(monkeypatch,change):
    reader,source,read,put,ptr=arena(monkeypatch)
    assert reader._read_once().status=='ok'
    from mm_assist.memory.readers.living_skill_ui import _Objects
    o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+5))
    framework=reader._objs['FrameworkSingleton'][0];containers=reader._objs['SystemContainers'][0]
    if change=='root':put(o.field(framework,'<ComponentInvoker>k__BackingField'),'<Q',0)
    elif change=='singular':
        entry=reader._owner_metadata
        values=next(values[0] for key,values in entry.items() if 'SingularEntity' in values[0])
        put(containers+values['SingularEntity'][0],'<Q',0)
    elif change=='metadata':
        values=next(values[0] for values in reader._owner_metadata.values() if 'SingularEntity' in values[0])
        label=values['SingularEntity'][3];put(label,'<B',ord('X'))
    elif change=='component':
        component=reader._objs['InventoryVisibleDataComponent'][0]
        put(component,'<Q',ptr(framework))
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    info=reader._read_once()
    assert info.status=='owner_unready' and info.channel_sheet_id is None and not info.display_name
    assert reader._owner_error and all(reader._objs[name]==[] for name in reader._owner_keys)


def test_null_singular_alias_does_not_replace_current_component(monkeypatch):
    reader,source,*_=arena(monkeypatch);reader._read_once()
    for name in ('ChannelIdentifierComponent','CombatUIComponent','DialoguePlayerComponent'):
        assert len(reader._objs[name])==1
        assert reader._objs[name]==source['samples'][0]['objects'][name]


def test_known_empty_ui_states_do_not_trigger_warm_scan(monkeypatch):
    reader,source,*_=arena(monkeypatch)
    monkeypatch.setattr(reader,'_ensure_proc',lambda **kw:True)
    monkeypatch.setattr(reader,'_resolve_klasses',lambda:True)
    monkeypatch.setattr(reader,'_apply_warm_seeds',lambda *a:0)
    monkeypatch.setattr(reader,'_save_warm_seeds',lambda *a,**kw:None)
    info,objects=reader.warm_bundle(extra_limits={name:1 for name in (
        *scene._UI_REFRESH_LIMITS,'SkillButtonsUI','SkillButtonsUIComponent','SystemContainers')})
    assert info.status=='ok'
    assert all(objects[name]==[] for name in ('NewProfileUIState','SideNavigationUIState','CraftingHubUIState'))


def test_extra_unowned_types_keep_existing_generic_discovery(monkeypatch):
    reader,*_=arena(monkeypatch);reader._klasses['ExtraFixtureType']=0x10000;calls=[]
    monkeypatch.setattr(scene,'scan_klass_objects_multi',lambda h,classes,**kw:calls.append(classes) or {})
    reader._collect_many({'ExtraFixtureType':1,'ChannelIdentifierComponent':1})
    assert calls==[{'ExtraFixtureType':0x10000}] and reader._objs['ChannelIdentifierComponent']


@pytest.mark.parametrize('change',['closed','new_process'])
def test_old_owner_capture_cannot_publish_after_reader_lifecycle_changes(monkeypatch,change):
    reader,*_=arena(monkeypatch);assert reader._read_once().status=='ok'
    expected={'new_generation':[0x90000]};original=process.MemorySnapshot.validate
    def changed(snapshot,*a,**kw):
        result=original(snapshot,*a,**kw)
        if change=='closed':reader._closed=True
        else:reader._pid+=1;reader._ga+=1
        reader._objs=copy.deepcopy(expected)
        return result
    monkeypatch.setattr(process.MemorySnapshot,'validate',changed)
    result=reader._current_owned(reader._cfg['typeinfo_rva'])
    assert result and reader._objs==expected


def test_missing_framework_does_not_scan_replacement_game_space(monkeypatch):
    reader,source,read,put,ptr=arena(monkeypatch)
    assert reader._read_once().status=='ok'
    klass=ptr(reader._ga+reader._cfg['typeinfo_rva']['FrameworkSingleton'])
    put(ptr(klass+0xb8),'<Q',0)
    assert reader._read_once().status=='owner_unready'
    reader._prime_gamespace_api(rescan=True)
    assert reader._objs['GameSpaceAPI']==[]
