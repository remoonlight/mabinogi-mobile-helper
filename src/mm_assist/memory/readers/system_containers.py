"""SystemContainers 单例只读。TypeInfo RVA 由调用方 json 提供，不改 A 档。"""

from __future__ import annotations

from collections.abc import Iterator
import struct

from mm_assist.memory.il2cpp import resolve_klass, scan_klass_objects
from mm_assist.memory.process import read_ptr


def _metadata_blocks(fields):
    groups=[]
    for address,raw in sorted(fields,key=lambda item:(item[0],len(item[1]))):
        if groups and groups[-1][0]<=address<=groups[-1][0]+len(groups[-1][1]) and max(
                address+len(raw),groups[-1][0]+len(groups[-1][1]))-groups[-1][0]<=32768:
            start,data=groups[-1];offset=address-start;overlap=min(len(raw),len(data)-offset)
            if data[offset:offset+overlap]!=raw[:overlap]:raise ValueError('metadata overlap changed')
            data.extend(raw[overlap:])
        else:groups.append((address,bytearray(raw)))
    return tuple((address,bytes(raw)) for address,raw in groups)


def current_components(snapshot,ga,framework_rva,names,*,metadata=None):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    o=_Objects(snapshot);klass=resolve_klass(snapshot.handle,ga,framework_rva)
    root=o.typed(o.ptr(o.ptr(klass+0xb8)),'FrameworkSingleton')
    if o.ptr(root)!=klass:raise ValueError('framework binding')
    containers=o.link(root,'<ComponentInvoker>k__BackingField','SystemContainers')
    owner=o.ptr(containers);table=o.ptr(owner+0x80)
    count=struct.unpack('<H',o.raw(owner+0x120,2))[0]
    if not 0<count<=4096 or not table:raise ValueError('component metadata')
    key=(owner,table,count,tuple(names))
    if metadata is not None and metadata[0]==key:entries=metadata[1]
    else:
        entries={}
        for i in range(count):
            address=table+i*32;raw=o.raw(address,32)
            label,_,declaring,offset,_=struct.unpack('<QQQiI',raw);name=o.cstring(label)
            if name not in names:continue
            if declaring!=owner or name in entries or not 16<=offset<=65536:raise ValueError('component field binding')
            entries[name]=(offset,address,raw)
        if set(entries)!=set(names):raise ValueError('component fields missing')
    components={}
    for name,(offset,address,raw) in entries.items():
        if o.raw(address,32)!=raw:raise ValueError('component metadata changed')
        components[name]=o.typed(o.ptr(containers+offset),name)
    return containers,components,(key,entries)


def current_entity_components(snapshot,ga,framework_rva,names,*,metadata=None,facts=None):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    o=_Objects(snapshot);cache={} if metadata is None else metadata
    def selected(obj,wanted):
        owner=o.ptr(obj);table=o.ptr(owner+0x80)
        count=struct.unpack('<H',o.raw(owner+0x120,2))[0]
        if not 0<count<=4096 or not table:raise ValueError('entity metadata')
        key=(owner,table,count,tuple(sorted(wanted)))
        entries=None
        if key in cache:
            entries,rows,labels=cache[key]
            if any(o.raw(address,len(raw))!=raw for address,raw in (*rows,*labels)):entries=None
        if entries is None:
            entries={};rows=[];labels=[]
            for index in range(count):
                address=table+index*32;raw=o.raw(address,32)
                label,_,declaring,offset,_=struct.unpack('<QQQiI',raw)
                name=o.cstring(label)
                rows.append((address,raw));labels.append((label,o.raw(label,160)))
                if name not in wanted:continue
                if declaring!=owner or name in entries or not 16<=offset<=65536:
                    raise ValueError('entity field binding')
                entries[name]=(offset,address,raw,label,o.raw(label,160))
            cache[key]=(entries,_metadata_blocks(rows),_metadata_blocks(labels))
        result={}
        for name,(offset,address,raw,label,text) in entries.items():
            if o.raw(address,32)!=raw or o.raw(label,160)!=text:raise ValueError('entity metadata changed')
            result[name]=o.ptr(obj+offset)
        return result
    klass=resolve_klass(snapshot.handle,ga,framework_rva)
    root=o.typed(o.ptr(o.ptr(klass+0xb8)),'FrameworkSingleton')
    if o.ptr(root)!=klass:raise ValueError('framework binding')
    containers=o.link(root,'<ComponentInvoker>k__BackingField','SystemContainers')
    wanted=set(names)|{'SingularEntity','SkillButtonsUIComponent'}
    direct=selected(containers,wanted)
    singular=o.typed(direct.pop('SingularEntity',0),'SingularEntity')
    owned={}
    for values in (direct,selected(singular,wanted)):
        for name,obj in values.items():
            objects=owned.setdefault(name,[])
            if obj:
                o.typed(obj,name)
                if obj not in objects:objects.append(obj)
    if 'SkillButtonsUI' in names:
        owned['SkillButtonsUI']=[]
        for obj in owned.get('SkillButtonsUIComponent',[]):
            ui=o.link(obj,'ui')
            if ui:owned['SkillButtonsUI'].append(o.typed(ui,'SkillButtonsUI'))
    if 'GameSpaceAPI' in names or 'GameSpaceSheetData' in names:
        api=o.link(root,'<GameSpaceAPI>k__BackingField','GameSpaceAPI');owned['GameSpaceAPI']=[api]
        if 'GameSpaceSheetData' in names:
            sheet=o.link(api,'<CurrentGameSpaceSheetData>k__BackingField')
            owned['GameSpaceSheetData']=[o.typed(sheet,'GameSpaceSheetData')] if sheet else []
    owned['FrameworkSingleton']=[root];owned['SystemContainers']=[containers]
    if facts is not None and 'ChannelIdentifierComponent' in names:
        facts['channel']=None
        components=owned.get('ChannelIdentifierComponent',[])
        cid=o.integer(o.field(root,'<CurrentChannelSheetId>k__BackingField'))
        if len(components)==1 and cid not in (0,-1):
            component=components[0]
            if cid==o.integer(o.field(component,'<ChannelSheetId>k__BackingField')):
                flags=tuple(o.flag(o.field(component,'<'+key+'>k__BackingField')) for key in (
                    'IsPlayerInDungeon_DoNotUseThis','IsPlayerInNormalField_DoNotUseThis','IsChangingChannel'))
                facts['channel']=(component,cid,*flags)
    return {name:objects for name,objects in owned.items() if name in names},cache


def iter_system_containers_objs(hproc, ga: int, typeinfo_rva: int) -> Iterator[int]:
    if not ga or not typeinfo_rva:
        return
    klass = resolve_klass(hproc, ga, typeinfo_rva)
    if not klass:
        return
    for obj in scan_klass_objects(hproc, klass, max_hits=8, max_wall_s=3.0):
        if read_ptr(hproc, obj) == klass:
            yield int(obj)


def read_sc_component(
    hproc, ga: int, sc_rva: int, field_off: int, expected_klass: int
) -> int | None:
    """在多份 SC 堆命中里，挑字段 klass 对得上的那份。"""
    if not expected_klass:
        return None
    for sc in iter_system_containers_objs(hproc, ga, sc_rva):
        comp = read_ptr(hproc, sc + int(field_off))
        if not comp:
            continue
        if read_ptr(hproc, comp) == expected_klass:
            return int(comp)
    return None
