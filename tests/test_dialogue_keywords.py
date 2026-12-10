import copy,json,struct,time
from pathlib import Path

import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import dialogue_ui,facility_ui,system_containers,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects

FIXTURE=Path(__file__).parent/'fixtures/mmml_controls/keyword_owner_20261207.json'


def arena(monkeypatch):
    source=json.loads(FIXTURE.read_text('utf8'));data={}
    for field in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(system_containers,'resolve_klass',lambda *a:source['framework_klass'])
    monkeypatch.setattr(dialogue_ui,'resolve_klass',lambda handle,ga,rva:source['uiapi_klass'] if rva==source['uiapi_rva'] else source['name_table_klass'])
    def snapshot(*a,**kw):return process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3)
    monkeypatch.setattr(dialogue_ui,'MemorySnapshot',snapshot)
    return source,_Objects(snapshot()),put


def synthetic_menu():
    source=json.loads((FIXTURE.parent/'hub.json').read_text('utf8'))['fact']['render']
    render=copy.deepcopy(source);render['root_attributes']=[]
    from mm_assist.memory.readers.mmml_ui import select_buttons
    native=select_buttons(render);hit=native['buttons']['金屬加工'];event=[0,1234]
    element=next(e for e in render['elements'] if e['ptr']==hit['element']);element['click_event']=event
    rows=[{'displayName':'金屬加工','keywordId':301,'isEnable':True,'onClickEvent':event}]
    return render,rows,hit


def synthetic_model(source,o,put,*,special=False):
    off={key:int(value,0) if isinstance(value,str) else value for key,value in facility_ui._config()['offsets'].items()}
    root,root_id=source['result']['render']['view_root'];cursor=0x100000000000
    def allocate(size):
        nonlocal cursor
        result=cursor;cursor+=size+32;put(result,'<'+str(size)+'s',bytes(size));return result
    values=o.link(root,'xvalueObjects');old_values=o.ptr(values+off['Dict.values']);empty=o.ptr(old_values+0x20)
    string_klass=o.ptr(empty)
    def string(value):
        data=value.encode('utf-16-le');address=allocate(0x14+len(data));put(address,'<Q',string_klass)
        put(address+0x10,'<i',len(value));put(address+0x14,'<'+str(len(data))+'s',data);return address
    static=o.ptr(source['name_table_klass']+0xb8);names=o.ptr(static+off['NameTable.strings'])
    raw=[];strings=[]
    for index,(label,kind) in enumerate(dialogue_ui.BUTTON_SCHEMA.items(),1):
        put(names+0x20+index*8,'<Q',string(label))
        value=1 if kind==1 else 301 if kind==5 else 0
        high,low=(0,1235) if kind==8 else (0,0)
        raw.append(struct.pack('<iBBHi',index,kind,high,low,value))
        if kind==6:strings.append(((4,index),string('修理' if label=='displayName' else '')))
    def dictionary(obj,entries,key_format):
        key_size=struct.calcsize(key_format);keys=allocate(0x20+len(entries)*key_size);values=allocate(0x20+len(entries)*8)
        put(keys+0x18,'<i',len(entries));put(values+0x18,'<i',len(entries))
        put(obj+off['Dict.count'],'<i',len(entries));put(obj+off['Dict.keys'],'<Q',keys);put(obj+off['Dict.values'],'<Q',values)
        for i,(key,value) in enumerate(entries):put(keys+0x20+i*key_size,key_format,*key);put(values+0x20+i*8,'<Q',value)
    def packed(offset,count):return struct.unpack('<Q',struct.pack('<iHH',offset,count,count))[0]
    entries=[((root_id,),packed(0,10)),((4,),packed(10,len(raw)))]
    if special:
        for index,label in ((12,'buttonType'),(13,'buttons')):put(names+0x20+index*8,'<Q',string(label))
        entries.append(((5,),packed(10+len(raw),2)))
        raw.extend([struct.pack('<iBBHi',12,6,0,0,0),struct.pack('<iBBHi',13,7,0,0,6)])
    attributes=o.link(root,'attributes');array=o.ptr(attributes+off['Attrs.array'])
    dictionary(o.ptr(attributes+off['Attrs.table']),entries,'<I')
    rows=o.snapshot.read(array+0x20,120);new=allocate(0x20+120+len(raw)*12);put(new+0x18,'<i',10+len(raw))
    put(new+0x20,'<120s',rows);put(new+0x20+120,'<'+str(len(raw)*12)+'s',b''.join(raw));put(attributes+off['Attrs.array'],'<Q',new)
    child_ids=[1,2,3,5,6,4] if special else [1,2,3,4]
    child_lists=[((0,),packed(0,1)),((1,),packed(1,2))]+([((2,),packed(3,1)),((5,),packed(4,1)),((6,),packed(5,1))] if special else [((3,),packed(3,1))])
    children=o.link(root,'childrenInfo');child_array=allocate(0x20+len(child_ids)*4)
    put(child_array+0x18,'<i',len(child_ids));put(child_array+0x20,'<'+'I'*len(child_ids),*child_ids)
    put(children+off['Attrs.array'],'<Q',child_array)
    dictionary(o.ptr(children+off['Attrs.table']),child_lists,'<I')
    dictionary(o.link(root,'xvalueObjects'),strings,'<II')
    return new+0x20+120


def test_actual_current_keyword_owner_is_hidden_despite_active_handle(monkeypatch):
    source,o,put=arena(monkeypatch)
    assert o.flag(o.field(source['ui'],'shouldActive')) is True
    assert dialogue_ui._keyword_descriptors(o.snapshot,source['ga'],source['result']['render'])==[]
    assert dialogue_ui.read_dialogue_keywords(1,source['ga'],source['framework_rva'],source['uiapi_rva'])==source['fact']


@pytest.mark.parametrize('fault',[None,'special_group','schema','boolean','duplicate_attribute','list_bound','wrong_root_children','wrong_group_children'])
def test_synthetic_descriptor_bytes_follow_schema_and_current_list_ownership(monkeypatch,fault):
    source,o,put=arena(monkeypatch);row=synthetic_model(source,o,put,special=fault in ('special_group','wrong_group_children'))
    if fault=='schema':put(row+4,'<B',6)
    elif fault=='boolean':put(row+4*12+8,'<i',0x80)
    elif fault=='duplicate_attribute':put(row+12,'<i',1)
    elif fault in ('list_bound','wrong_root_children','wrong_group_children'):
        root=source['result']['render']['view_root'][0];off=facility_ui._config()['offsets']
        array=o.ptr(o.link(root,'childrenInfo')+int(off['Attrs.array'],0))
        put(array+0x18 if fault=='list_bound' else array+0x30 if fault=='wrong_group_children' else array+0x28,'<i',1 if fault=='list_bound' else 5)
    snapshot=dialogue_ui.MemorySnapshot()
    if fault not in (None,'special_group'):
        with pytest.raises(ValueError):dialogue_ui._keyword_descriptors(snapshot,source['ga'],source['result']['render'])
    else:
        rows=dialogue_ui._keyword_descriptors(snapshot,source['ga'],source['result']['render'])
        assert rows==[{'keywordId':301,'displayName':'修理','iconPath':'','onClickEvent':[0,1234],'isEnable':True,
                       'disableReasonText':'','type':'','needShake':True,'needTargetMark':True,'hasTooltip':True,'tooltipText':''}]
        current=_Objects(snapshot);root=source['result']['render']['view_root'][0]
        off={key:int(value,0) if isinstance(value,str) else value for key,value in facility_ui._config()['offsets'].items()}
        for key,size in [('attributes',4),('childrenInfo',4),('xvalueObjects',8)]:
            table=current.link(root,key)
            if key!='xvalueObjects':table=current.ptr(table+off['Attrs.table'])
            count=current.integer(table+off['Dict.count']);start=current.ptr(table+off['Dict.keys'])+0x20
            assert count>1
            assert [(a,n) for a,n in snapshot.checked if start<=a<start+count*size]==[(start,count*size)]
            old=snapshot.checked[start,count*size][-1]
            put(start+count*size-1,'<B',old^1)
            diagnostic={}
            assert not snapshot.validate(diagnostic) and diagnostic['error'].startswith('changed:')
            put(start+count*size-1,'<B',old)
            assert snapshot.validate()


@pytest.mark.parametrize('fault',['invalid_visibility','destroyed_scope','root_changed','snapshot_changed','deadline'])
def test_current_keyword_state_never_uses_invalid_or_destroyed_data(monkeypatch,fault):
    source,o,put=arena(monkeypatch);component=source['component']
    if fault=='invalid_visibility':put(o.field(component,'isKeywordDisplaying'),'<B',0x80)
    elif fault=='destroyed_scope':
        put(o.field(component,'isKeywordDisplaying'),'<B',1)
        put(o.field(o.link(component,'uiResourceScope'),'isDestroyed'),'<B',1)
    elif fault=='root_changed':put(o.field(component,'dialogueKeywordUIViewModel'),'<Q',0);put(o.field(component,'isKeywordDisplaying'),'<B',1)
    elif fault=='snapshot_changed':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    else:
        o.snapshot.deadline=time.perf_counter()-1
        monkeypatch.setattr(dialogue_ui,'MemorySnapshot',lambda *a,**kw:o.snapshot)
    assert dialogue_ui.read_dialogue_keywords(1,source['ga'],source['framework_rva'],source['uiapi_rva']) is None


@pytest.mark.parametrize('cover',['component_flag','actual_players'])
def test_active_keyword_read_rejects_other_ui_players_before_render(monkeypatch,cover):
    source,o,put=arena(monkeypatch);put(o.field(source['component'],'isKeywordDisplaying'),'<B',1)
    if cover=='component_flag':put(o.field(source['component'],'hasAnyPlayerInUIStackingService'),'<B',1)
    else:monkeypatch.setattr(dialogue_ui,'_ui_instances',lambda *a,**kw:(source['stacking'],{'ButtonCommonPopupInstance':123}))
    monkeypatch.setattr(dialogue_ui,'read_owned_mmml_render',lambda *a,**kw:pytest.fail('covered keyword read rendered'))
    diagnostic={}
    assert dialogue_ui.read_dialogue_keywords(1,source['ga'],source['framework_rva'],source['uiapi_rva'],diagnostics=diagnostic) is None
    assert diagnostic['error']=='keyword window covered'


def test_synthetic_keyword_event_zero_is_valid_and_disabled_model_blocks_hit():
    render,rows,hit=synthetic_menu();view=dialogue_ui._select_keywords(render,rows)
    assert list(view['buttons'])==list(view['positions'])==['金屬加工']
    assert view['buttons']['金屬加工']=={**hit,'keyword_id':301}
    rows[0]['isEnable']=False
    assert not dialogue_ui._select_keywords(render,rows)['buttons']['金屬加工']['usable']


@pytest.mark.parametrize('fault',['label_event_mismatch','duplicate_event','duplicate_id','duplicate_name','invalid_event','dirty'])
def test_keyword_caption_cannot_authorize_a_different_or_ambiguous_event(fault):
    render,rows,hit=synthetic_menu()
    if fault=='label_event_mismatch':rows[0]['onClickEvent']=[0,1235]
    elif fault in ('duplicate_event','duplicate_id','duplicate_name'):
        rows.append({**rows[0],'displayName':'結束對話','keywordId':302,'onClickEvent':[0,1235]})
        key={'duplicate_event':'onClickEvent','duplicate_id':'keywordId','duplicate_name':'displayName'}[fault]
        rows[1][key]=rows[0][key]
    elif fault=='invalid_event':rows[0]['onClickEvent']=[0,0]
    else:next(e for e in render['elements'] if not e['parent'])['layout_dirty']=1
    assert dialogue_ui._select_keywords(render,rows) is None


def test_synthetic_active_keyword_pipeline_uses_same_owner_snapshot(monkeypatch):
    source,o,put=arena(monkeypatch);put(o.field(source['component'],'isKeywordDisplaying'),'<B',1)
    synthetic_model(source,o,put,special=True)
    render,rows,hit=synthetic_menu();seen=[];render['view_root']=source['result']['render']['view_root']
    for element in render['elements']:
        for key in ('text','raw_text'):
            if element.get(key)=='金屬加工':element[key]='修理'
    def owned(snapshot,ga,ui,vm,**kw):
        seen.append((snapshot,ui,vm));return {'render':render,'identity':[vm,ui]}
    monkeypatch.setattr(dialogue_ui,'read_owned_mmml_render',owned)
    fact=dialogue_ui.read_dialogue_keywords(1,source['ga'],source['framework_rva'],source['uiapi_rva'])
    assert fact['present'] and fact['buttons']['修理']['usable'] and fact['models']==['修理']
    assert seen[0][1:]==(source['ui'],source['vm'])
    assert seen[0][0].checked and fact['identity']==[source['component'],source['stacking'],source['vm'],source['ui']]


def test_dialogue_reader_keeps_process_identity_checks(monkeypatch):
    from contextlib import contextmanager
    source,o,put=arena(monkeypatch);reader=ui_stack.Il2CppUiStackReader()
    reader._h=1;reader._pid=99;reader._ga=source['ga'];identity={'pid':99,'birth':12}
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:99)
    from mm_assist.memory import il2cpp
    @contextmanager
    def slot(**kw):yield True
    monkeypatch.setattr(il2cpp,'ui_memory_read_slot',slot)
    fact=reader.read_dialogue_ui()
    assert fact['present'] is False and fact['game_pid']==99 and fact['process_identity']==identity
    calls=iter([identity,{'pid':99,'birth':13}])
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:next(calls))
    diagnostic={};assert reader.read_dialogue_ui(diagnostics=diagnostic) is None
    assert diagnostic['error']=='process_binding_changed'
    reader._h=None
