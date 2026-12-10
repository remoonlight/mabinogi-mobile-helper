import struct
import time

from mm_assist.memory.il2cpp import parse_int,resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.facility_ui import _config,read_owned_mmml_render
from mm_assist.memory.readers.living_skill_ui import _Objects,_ui_instances
from mm_assist.memory.readers.mmml_ui import select_buttons
from mm_assist.memory.readers.system_containers import current_entity_components

ROOT_SCHEMA={'specialGroups':7,'generalButtons':7,'hasBubbleButton':1,'playInAnimation':1,
             'onCreatedKeywords':8,'forceShakeEpoch':3,'displayTooltipKeywordId':5,
             'displayTooltipText':6,'displayTooltipEpoch':3,'displayTooltipNegative':1}
BUTTON_SCHEMA={'keywordId':5,'displayName':6,'iconPath':6,'onClickEvent':8,'isEnable':1,
               'disableReasonText':6,'type':6,'needShake':1,'needTargetMark':1,'hasTooltip':1,'tooltipText':6}
BUTTON_SCHEMAS=(BUTTON_SCHEMA,{**BUTTON_SCHEMA,'controlKey':5,'needFocusing':1})


def _keyword_descriptors(snapshot,ga,render):
    o=_Objects(snapshot);off={k:parse_int(v) for k,v in _config()['offsets'].items()}
    root,root_id=render['view_root'];o.typed(root,'XForest')
    def pairs(obj,key_size=4):
        count=o.integer(obj+off['Dict.count']);keys=o.ptr(obj+off['Dict.keys']);values=o.ptr(obj+off['Dict.values'])
        if not 0<=count<=4096:raise ValueError('keyword table bound')
        if not count:return {}
        if min(o.integer(keys+0x18),o.integer(values+0x18))<count:raise ValueError('keyword table arrays')
        names=list(struct.iter_unpack('<I' if key_size==4 else '<II',snapshot.read(keys+0x20,count*key_size)))
        if len(set(names))!=count:raise ValueError('keyword table duplicate')
        return {key[0] if key_size==4 else key:o.ptr(values+0x20+i*8) for i,key in enumerate(names)}
    def lists(key):
        obj=o.link(root,key,'MMDictionaryOfList`2');o.integer(obj+off['Attrs.version'])
        return pairs(o.ptr(obj+off['Attrs.table'])),o.ptr(obj+off['Attrs.array'])
    attrs,attr_array=lists('attributes');children,child_array=lists('childrenInfo')
    objects=pairs(o.link(root,'xvalueObjects','MMDictionary`2'),8)
    klass=resolve_klass(snapshot.handle,ga,parse_int(_config()['semantic_model']['typeinfo_rva']))
    if o.cstring(o.ptr(klass+0x10))!='UniqueStringErinn':raise ValueError('keyword names type')
    static=o.ptr(klass+0xb8);names=o.ptr(static+off['NameTable.strings']);count=o.integer(static+off['NameTable.next_index'])
    if not 0<count<=o.integer(names+0x18)<=1000000:raise ValueError('keyword names bound')
    def unpack(table,array,key,size,fmt):
        if key not in table:return []
        start,capacity,length=struct.unpack('<iHH',struct.pack('<Q',table[key]))
        if start<0 or not 0<=length<=capacity<=256 or start+length>o.integer(array+0x18):raise ValueError('keyword list bound')
        return list(struct.iter_unpack(fmt,snapshot.read(array+0x20+start*size,length*size))) if length else []
    def row(key,schema):
        result={}
        for name,kind,high,low,value in unpack(attrs,attr_array,key,12,'<iBBHi'):
            if not 0<name<count:raise ValueError('keyword name index')
            label=o.text(o.ptr(names+0x20+name*8))
            if label in result:raise ValueError('keyword attribute duplicate')
            if kind==6:
                pointer=objects.get((key,name),0);value=o.text(pointer) if pointer else ''
            elif kind==8:value=[value,((high<<16)|low)-1]
            elif high or low:raise ValueError('keyword scalar payload')
            if kind==1:
                if value not in (1,2):raise ValueError('keyword boolean')
                value=value==1
            result[label]=(kind,value)
        schemas=(schema,) if isinstance(schema,dict) else schema
        if {name:kind for name,(kind,value) in result.items()} not in schemas:raise ValueError('keyword schema')
        return {name:value for name,(kind,value) in result.items()}
    def members(key):
        ids=[value for value, in unpack(children,child_array,key,4,'<I')]
        if any(value<1 for value in ids) or len(set(ids))!=len(ids):raise ValueError('keyword child duplicate')
        return ids
    data=row(root_id,ROOT_SCHEMA)
    if sorted(members(root_id))!=sorted([data['specialGroups'],data['generalButtons']]):raise ValueError('keyword root children')
    ids=members(data['generalButtons'])
    for group in members(data['specialGroups']):
        data=row(group,{'buttonType':6,'buttons':7})
        if members(group)!=[data['buttons']]:raise ValueError('keyword group children')
        ids.extend(members(data['buttons']))
    if len(ids)>64 or len(set(ids))!=len(ids):raise ValueError('keyword row duplicate')
    return [row(key,BUTTON_SCHEMAS) for key in ids]


def _select_keywords(render,rows):
    labels={};events=set();ids=set()
    for row in rows:
        label=row['displayName'];event=row['onClickEvent'];key=row['keywordId']
        if (not label or label!=label.strip() or label in labels or key<1 or key in ids
                or len(event)!=2 or event[0]<0 or event[1]<1 or tuple(event) in events):return None
        labels[label]=row;events.add(tuple(event));ids.add(key)
    view=select_buttons({**render,'button_permissions':[{'event':row['onClickEvent'],'enabled':row['isEnable']} for row in rows]})
    if view is None:return None
    elements={element['ptr']:element for element in render['elements']};buttons={}
    for label,hit in view['buttons'].items():
        if label not in labels:continue
        if elements[hit['element']].get('click_event')!=labels[label]['onClickEvent']:return None
        buttons[label]={**hit,'keyword_id':labels[label]['keywordId']}
    return {**view,'buttons':buttons,'positions':{label:hit['rect'] for label,hit in buttons.items()},'models':list(labels)}


def read_dialogue_keywords(handle,ga,framework_rva,uiapi_rva,*,budget_s=.18,diagnostics=None):
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        components,_=current_entity_components(snapshot,ga,framework_rva,{'DialogueInteractionUIComponent'})
        component,=components['DialogueInteractionUIComponent']
        shown=o.flag(o.field(component,'isKeywordDisplaying'))
        fact={'profile':'npc_keywords','src':'mmml','present':shown,'buttons':{},'identity':[component]}
        if shown:
            scope=o.link(component,'uiResourceScope','UIResourceScope')
            if o.flag(o.field(scope,'isDestroyed')):raise ValueError('keyword resource destroyed')
            stacking,instances=_ui_instances(o,resolve_klass(handle,ga,uiapi_rva),allow_empty=True)
            if instances or o.flag(o.field(component,'hasAnyPlayerInUIStackingService')):raise ValueError('keyword window covered')
            fact['identity'].append(stacking)
            vm=o.link(component,'dialogueKeywordUIViewModel','MMMLUIViewModel`2');ui=o.link(vm,'handle','MMMLUIHandle')
            result=read_owned_mmml_render(snapshot,ga,ui,vm,diagnostics=diagnostics,_validate=False)
            if result is None:return None
            view=_select_keywords(result['render'],_keyword_descriptors(snapshot,ga,result['render']))
            if view is None:raise ValueError('keyword render/model binding')
            fact.update(view);fact['identity']+=result['identity']
        return fact if snapshot.validate(diagnostics) else None
    except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
        if diagnostics is not None:diagnostics['error']=str(exc)
        return None
