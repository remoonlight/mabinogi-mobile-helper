import struct
import time

from mm_assist.memory.il2cpp import parse_int, resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.button_hits import load_config
from mm_assist.memory.readers.facility_ui import _config
from mm_assist.memory.readers.living_skill_ui import _Objects


FATAL_TAG='SystemAlert.UnrecoverableErrorUI'


def _error_texts(o,forest,root,names,name_count,off):
    def pairs(table,key_size=4):
        count=o.integer(table+off['Dict.count']);keys=o.ptr(table+off['Dict.keys']);values=o.ptr(table+off['Dict.values'])
        if not 0<=count<=4096 or not all(count<=o.integer(a+0x18)<=8192 for a in (keys,values)):
            raise ValueError('alert model bounds')
        keys=list(struct.iter_unpack('<I' if key_size==4 else '<II',o.raw(keys+0x20,count*key_size))) if count else []
        if len(set(keys))!=count:raise ValueError('alert model duplicates')
        return {key:o.ptr(values+0x20+i*8) for i,key in enumerate(keys)}
    attrs=o.link(forest,'attributes','MMDictionaryOfList`2');o.integer(attrs+off['Attrs.version'])
    packed=pairs(o.ptr(attrs+off['Attrs.table']))[(root,)]
    start,capacity,length=struct.unpack('<iHH',struct.pack('<Q',packed));array=o.ptr(attrs+off['Attrs.array'])
    if start<0 or not length==5<=capacity<=256 or start+length>o.integer(array+0x18):raise ValueError('alert attributes')
    objects=pairs(o.link(forest,'xvalueObjects','MMDictionary`2'),8);result={};schema={}
    for name,kind,high,low,value in struct.iter_unpack('<iBBHi',o.raw(array+0x20+start*12,length*12)):
        if not 0<name<name_count:raise ValueError('alert attribute name')
        label=o.text(o.ptr(names+0x20+name*8))
        if label in schema:raise ValueError('alert duplicate attribute')
        schema[label]=kind
        if kind==6:
            pointer=objects.get((root,name),0);result[label]=o.text(pointer) if pointer else ''
    if schema!={'error1':6,'error2':6,'errorCode':6,'closeCaption':6,'closeEvent':8}:raise ValueError('alert schema')
    return result


def read_mmml_windows(handle, ga, uiapi_rva, *, budget_s=.18, diagnostics=None, _snapshot=None, _validate=True):
    snapshot=_snapshot or MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        config=_config();off={k:parse_int(v) for k,v in config['offsets'].items()}
        native={k:parse_int(v) for k,v in load_config()['offsets'].items()}
        api=resolve_klass(handle,ga,uiapi_rva)
        if not api:raise ValueError('typeinfo_unready')
        offset=o.fields(api)['<System>k__BackingField']
        if not 0<=offset<=4096:raise ValueError('UI system static offset')
        system=o.typed(o.ptr(o.ptr(api+0xb8)+offset),'UISystem')
        service=o.link(system,'<MMML>k__BackingField','MMMLService')
        if o.link(service,'uiSystem')!=system or not o.flag(o.field(service,'<IsInitialized>k__BackingField')):
            raise ValueError('MMML system binding')
        table=o.link(service,'entryMap','MMDictionary`2')
        def arrays(table,limit):
            count=o.integer(table+off['Dict.count'])
            keys=o.ptr(table+off['Dict.keys']);values=o.ptr(table+off['Dict.values'])
            if not 0<=count<=limit or not all(count<=o.integer(a+0x18)<=4096 for a in (keys,values)):
                raise ValueError('MMML dictionary bounds')
            ids=struct.unpack('<'+'I'*count,snapshot.read(keys+0x20,count*4)) if count else ()
            if len(set(ids))!=count:raise ValueError('MMML duplicate key')
            return ids,values
        ids,values=arrays(table,128)
        klass=resolve_klass(handle,ga,parse_int(config['semantic_model']['typeinfo_rva']))
        if not klass:raise ValueError('typeinfo_unready')
        static=o.ptr(klass+0xb8);names=o.ptr(static+off['NameTable.strings'])
        count=o.integer(static+off['NameTable.next_index'])
        if not 0<count<=o.integer(names+0x18)<=1000000:raise ValueError('MMML names bounds')
        rows=[];seen=set()
        for i,key in enumerate(ids):
            window=o.typed(o.ptr(values+0x20+8*i),'UnityMMMLWindow')
            if window in seen:raise ValueError('MMML duplicate window')
            seen.add(window)
            scope=o.typed(o.ptr(window+off['Window.scope']),'UIResourceScope')
            closing=o.flag(window+off['Window.closing'])
            if o.flag(scope+off['Scope.destroyed']):
                raise ValueError('MMML window closing')
            forest=o.typed(o.ptr(window+off['Window.root']),'XForest')
            root=o.integer(window+off['Window.root_id'])
            elements,data=arrays(o.link(forest,'elements','MMDictionary`2'),4096)
            if root not in elements or o.name(data)!='ElementData[]' or o.integer(o.ptr(data)+0x100)!=16:
                raise ValueError('MMML root element')
            tag=struct.unpack('<I',snapshot.read(data+0x20+elements.index(root)*16,4))[0]
            if not 0<tag<count:raise ValueError('MMML root tag')
            root_tag=o.text(o.ptr(names+0x20+tag*8))
            if not root_tag or closing and root_tag.startswith('SystemAlert.'):
                raise ValueError('MMML window closing')
            ui=o.link(window,'RootUI','MMMLWindowUI')
            obj=o.link(ui,'<RootObject>k__BackingField','UIGameObject')
            if o.link(obj,'<UISystem>k__BackingField')!=system:raise ValueError('MMML UI ownership')
            game=o.link(obj,'gameObject','GameObject');ptr=o.ptr(game+native['UnityObject.m_CachedPtr'])
            if ptr<0x10000:raise ValueError('MMML native object')
            active=o.flag(ptr+native['GameObject.activeSelf'])
            visible=snapshot.read(ptr+native['GameObject.activeInHierarchy'],1)[0]
            if visible not in (0,1) or visible and not active:raise ValueError('MMML hierarchy unavailable')
            row={'id':key,'window':window,'root_tag':root_tag,
                 'active_self':active,'visible':bool(visible)}
            if closing:row['closing']=True
            if row['root_tag']==FATAL_TAG and row['visible']:
                try:row['error_texts']=_error_texts(o,forest,root,names,count,off)
                except (ValueError,KeyError,TypeError,struct.error) as exc:row['model_error']=str(exc)
            rows.append(row)
        fact={'profile':'mmml_windows','src':'mmml','windows':rows,'identity':[system,service,table]}
        return fact if not _validate or snapshot.validate(diagnostics) else None
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None


def read_stop_ui(handle,ga,uiapi_rva,*,diagnostics=None):
    from mm_assist.memory.readers.network_ui import read_popup_messages
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+.25)
    windows=read_mmml_windows(handle,ga,uiapi_rva,diagnostics=diagnostics,_snapshot=snapshot,_validate=False)
    if windows is None:return None
    try:popups=read_popup_messages(snapshot,ga,uiapi_rva)
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        if not any(row['root_tag']==FATAL_TAG and row['visible'] for row in windows['windows']):return None
        popups=[]
    return {**windows,'profile':'system_alerts','popups':popups} if snapshot.validate(diagnostics) else None
