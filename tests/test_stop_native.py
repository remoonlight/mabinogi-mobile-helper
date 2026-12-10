import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import mmml_windows,network_ui,ui_stack
from mm_assist.memory.readers.facility_ui import _config
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.life_plan import game_stop
from mm_assist.perception.network_toast import read_alert_windows
from test_network_toast_native import windows
from test_native_network_retry import arena
from synthetic_stop_facts import stop_fact
from test_game_stop import life


def frame():return np.full((720,960,3),30,np.uint8)


@pytest.mark.parametrize('identities',[(),('runtime',),('disconnect',),('runtime','disconnect')])
def test_native_popup_messages_establish_identity_without_template_or_OCR(monkeypatch,identities):
    monkeypatch.setattr(game_stop,'_native_stop_fact',lambda:stop_fact(*identities))
    monkeypatch.setattr('cv2.matchTemplate',lambda *a,**k:pytest.fail('stop used image recognition'))
    assert game_stop.detect_game_stop(frame())==identities


@pytest.mark.parametrize('visible,texts',[
    pytest.param(False,None,id='None-False'),
    pytest.param(True,None,id='None-True'),
    pytest.param(True,{'error1':'異常','error2':'請關閉遊戲'},id='texts1-True'),
    pytest.param(True,{'error1':'與遊戲伺服器的連線已中斷。','error2':'請稍後再重新連線。'},id='texts2-True'),
    pytest.param(True,{'error1':'遊戲已執行過久。','error2':'請重新啟動遊戲。'},id='texts3-True')])
def test_known_unrecoverable_root_stops_even_if_message_model_is_unavailable(monkeypatch,visible,texts):
    root={'root_tag':mmml_windows.FATAL_TAG,'visible':visible,'error_texts':texts}
    monkeypatch.setattr(game_stop,'_native_stop_fact',lambda:{'windows':[root],'popups':[]})
    expected=() if not visible else ('disconnect',) if texts and '連線' in texts['error1'] else (
        ('runtime',) if texts and '過久' in texts['error1'] else ('unrecoverable',))
    assert game_stop.detect_game_stop(frame())==expected


def test_current_raw_stop_reader_pairs_MMML_and_popup_in_one_snapshot(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/mmml_controls/stop_current_20261208.json').read_text('utf8'))
    data={}
    for field in row['memory_fields']:
        for i,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    for module in (mmml_windows,network_ui):
        monkeypatch.setattr(module,'resolve_klass',lambda h,g,r:row['klasses'][str(r)])
    snapshot=process.MemorySnapshot
    monkeypatch.setattr(mmml_windows,'MemorySnapshot',lambda *a,**kw:snapshot(1,deadline=time.perf_counter()+3))
    fact=mmml_windows.read_stop_ui(1,row['game_assembly'],row['uiapi_rva'])
    assert fact=={k:v for k,v in row['fact'].items() if k not in {'game_pid','process_identity'}}
    assert fact['popups'][0]['title']=='網路連線狀態不穩定'
    monkeypatch.setattr(game_stop,'_native_stop_fact',lambda:fact)
    assert game_stop.detect_game_stop(frame())==()


def build_error_model(state):
    o=state.o;off={k:parse_int(v) for k,v in _config()['offsets'].items()};cursor=0x60000000
    def allocate(size):
        nonlocal cursor
        address=cursor;cursor+=size+32
        state.put(address,'<'+str(size)+'s',bytes(size));return address
    def obj(kind,size):
        address=allocate(size);klass=allocate(0x130);name=kind.encode()+b'\0';text=allocate(160)
        state.put(text,'<'+str(len(name))+'s',name);state.put(klass+0x10,'<Q',text);state.put(address,'<Q',klass)
        return address
    def array(raw,count):
        address=allocate(0x20+len(raw));state.put(address+0x18,'<i',count)
        if raw:state.put(address+0x20,'<'+str(len(raw))+'s',raw)
        return address
    def table(rows,key_fmt):
        address=obj('MMDictionary`2',0x80)
        keys=b''.join(struct.pack(key_fmt,*key) for key,value in rows)
        state.put(address+off['Dict.count'],'<i',len(rows))
        state.put(address+off['Dict.keys'],'<Q',array(keys,len(rows)))
        state.put(address+off['Dict.values'],'<Q',array(b''.join(struct.pack('<Q',v) for k,v in rows),len(rows)))
        return address
    window=state.source['fact']['windows'][0]['window'];forest=o.ptr(window+off['Window.root'])
    root=o.integer(window+off['Window.root_id']);elements=o.link(forest,'elements')
    keys=o.ptr(elements+off['Dict.keys']);values=o.ptr(elements+off['Dict.values']);count=o.integer(elements+off['Dict.count'])
    ids=struct.unpack('<'+'I'*count,o.raw(keys+0x20,count*4));tag=o.integer(values+0x20+ids.index(root)*16)
    klass=state.source['klasses'][str(parse_int(_config()['semantic_model']['typeinfo_rva']))]
    static=o.ptr(klass+0xb8);names=o.ptr(static+off['NameTable.strings']);string_klass=o.ptr(o.ptr(names+0x20+tag*8))
    def string(value):
        raw=value.encode('utf-16-le');address=allocate(0x14+len(raw));state.put(address,'<Q',string_klass)
        state.put(address+0x10,'<i',len(value));state.put(address+0x14,'<'+str(len(raw))+'s',raw);return address
    state.put(names+0x20+tag*8,'<Q',string(mmml_windows.FATAL_TAG))
    text={'error1':'與遊戲伺服器的連線已中斷。','error2':'請稍後再重新連線。','errorCode':'ERROR 83','closeCaption':'確認'}
    attrs=[];objects=[]
    for index,(label,value) in enumerate([*text.items(),('closeEvent',None)],1):
        state.put(names+0x20+index*8,'<Q',string(label))
        attrs.append(struct.pack('<iBBHi',index,6 if value is not None else 8,0,0,0))
        if value is not None:objects.append(((root,index),string(value)))
    attrs_obj=obj('MMDictionaryOfList`2',0x80)
    packed=struct.unpack('<Q',struct.pack('<iHH',0,5,5))[0]
    state.put(attrs_obj+off['Attrs.table'],'<Q',table([((root,),packed)],'<I'))
    attr_array=array(b''.join(attrs),5);state.put(attrs_obj+off['Attrs.array'],'<Q',attr_array)
    state.put(o.field(forest,'attributes'),'<Q',attrs_obj)
    state.put(o.field(forest,'xvalueObjects'),'<Q',table(objects,'<II'))
    ui=o.link(window,'RootUI');obj_root=o.link(ui,'<RootObject>k__BackingField')
    native=o.ptr(o.link(obj_root,'gameObject')+0x10);state.put(native+0x56,'<BB',1,1)
    return text,attr_array


@pytest.mark.parametrize('fault',['none','schema','length','duplicate','type'])
def test_declared_fatal_model_decodes_strings_and_never_clears_on_bad_model(windows,monkeypatch,fault):
    text,attrs=build_error_model(windows)
    if fault=='schema':windows.put(attrs+0x20,'<i',0)
    elif fault=='length':windows.put(attrs+0x18,'<i',0)
    elif fault=='duplicate':windows.put(attrs+0x20+12,'<i',1)
    elif fault=='type':windows.put(attrs+0x20+4,'<B',3)
    row=windows.source
    fact=mmml_windows.read_mmml_windows(1,row['game_assembly'],row['uiapi_rva'])
    assert fact is not None
    root=fact['windows'][0]
    if fault=='none':assert root['error_texts']==text
    else:assert root['model_error'] and 'error_texts' not in root
    monkeypatch.setattr(game_stop,'_native_stop_fact',lambda:{**fact,'popups':[]})
    assert game_stop.detect_game_stop(frame())==(('disconnect',) if fault=='none' else ('unrecoverable',))


@pytest.mark.parametrize('fault',['display_mismatch','hidden','transition','binding'])
def test_popup_text_requires_actual_model_visibility_and_binding(monkeypatch,fault):
    source,o,put=arena(monkeypatch)
    _,instances=network_ui._ui_instances(o,source['uiapi_klass'],allow_empty=True)
    popup=instances['ButtonCommonPopupInstance'];control=o.link(popup,'control')
    if fault=='display_mismatch':
        text=o.link(o.link(o.link(control,'frame'),'uiSlot'),'<Title>k__BackingField')
        put(0x70000000,'<Q',o.ptr(o.ptr(text+0xe0)));put(0x70000010,'<i',1)
        put(0x70000014,'<H',ord('X'));put(text+0xe0,'<Q',0x70000000)
    elif fault=='hidden':put(o.field(popup,'showingTriggered'),'<B',0)
    elif fault=='transition':put(o.field(o.link(popup,'transition'),'state'),'<i',1)
    elif fault=='binding':put(o.field(control,'uiSlot'),'<Q',0)
    with pytest.raises((ValueError,KeyError,struct.error)):
        network_ui.read_popup_messages(process.MemorySnapshot(1,deadline=time.perf_counter()+3),1,1)


def test_stop_publication_binds_current_client_process(monkeypatch):
    fact={'profile':'system_alerts','windows':[],'popups':[],'game_pid':123,'process_identity':{'pid':123,'verified':True}}
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:NS(read_stop_ui=lambda **kw:fact))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda _:124)
    with pytest.raises(game_stop.FrameUnavailable):read_alert_windows(NS(hwnd=1),stop=True)


@pytest.mark.parametrize('kind',['ButtonCommonPopupInstance','SimpleCommonPopupInstance'])
def test_declared_popup_variants_read_bound_runtime_message_without_button_geometry(monkeypatch,kind):
    source,o,put=arena(monkeypatch)
    _,instances=network_ui._ui_instances(o,source['uiapi_klass'],allow_empty=True)
    popup=instances['ButtonCommonPopupInstance'];control=o.link(popup,'control');transition=o.link(popup,'transition')
    data=o.link(o.link(o.link(o.link(control,'uiSlot'),'<Sources>k__BackingField'),'<DataSource>k__BackingField'),'data')
    def string(pointer,value):
        raw=value.encode('utf-16-le');put(pointer+0x10,'<i',len(value));put(pointer+0x14,'<'+str(len(raw))+'s',raw)
    for label,part,value in [('Title','frame','遊戲已執行過久。'),('Message','content','請重新啟動遊戲。')]:
        string(o.link(data,label),value)
        text=o.link(o.link(o.link(control,part),'uiSlot'),'<'+label+'>k__BackingField')
        string(o.ptr(text+0xe0),value)
        if label=='Message':string(o.link(control,'originalMessage'),value)
    if kind=='SimpleCommonPopupInstance':
        klass=0x70000000;fields=klass+0x200
        put(klass,'<336s',bytes(336));put(klass+0x10,'<Q',klass+0x150)
        name=kind.encode()+b'\0';put(klass+0x150,'<160s',name.ljust(160,b'\0'))
        put(klass+0x80,'<Q',fields);put(klass+0x120,'<H',3)
        for i,(label,offset) in enumerate([('content',0x60),('transition',0x68),('entityKey',0x70)]):
            pointer=klass+0x300+i*160;put(pointer,'<160s',(label.encode()+b'\0').ljust(160,b'\0'))
            put(fields+i*32,'<QQQiI',pointer,0,klass,offset,0)
        put(popup,'<Q',klass);put(popup+0x60,'<Q',control);put(popup+0x68,'<Q',transition)
    rows=network_ui.read_popup_messages(process.MemorySnapshot(1,deadline=time.perf_counter()+3),1,1)
    assert len(rows)==1 and rows[0]['instance_class']==kind
    monkeypatch.setattr(game_stop,'_native_stop_fact',lambda:{'windows':[],'popups':rows})
    assert game_stop.detect_game_stop(frame())==('runtime',)


@pytest.mark.parametrize('kind',['feed','claim','gather','repair'])
def test_unrecoverable_without_readable_message_preserves_every_business_queue(life,monkeypatch,kind):
    from dataclasses import replace
    from mm_assist.life_plan import controller,bar_ui
    current,tail=life;current=replace(current,kind=kind)
    controller._STATE.current=current;controller._STATE.queue[0]=current
    monkeypatch.setattr(game_stop,'_native_stop_fact',lambda:{'windows':[{
        'root_tag':mmml_windows.FATAL_TAG,'visible':True,'model_error':'unavailable'}],'popups':[]})
    monkeypatch.setattr('mm_assist.life_plan.execute.try_execute',lambda *a,**k:pytest.fail('input below fatal popup'))
    bar_ui.pump_life_once(None,NS(hwnd=123))
    state=controller.get_controller()
    assert state.paused and not state.running and state.queue==[current,tail]
    assert '無法繼續' in state.current_action
