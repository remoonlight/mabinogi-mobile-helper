import copy
import json
import struct
import threading
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import mmml_windows,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.perception.network_toast import network_unstable,TAG
from mm_assist.life_plan.game_stop import FrameUnavailable,NativeReadBusy
from test_network_wait import waiting


@pytest.fixture
def windows(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/windows_20261208.json').read_text('utf8'))
    data={}
    for field in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):
        data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(mmml_windows,'resolve_klass',lambda h,g,r:source['klasses'][str(r)])
    snapshot=process.MemorySnapshot
    monkeypatch.setattr(mmml_windows,'MemorySnapshot',lambda *a,**kw:snapshot(1,deadline=time.perf_counter()+3))
    return NS(source=source,data=data,put=put,o=_Objects(snapshot(1,deadline=time.perf_counter()+3)))


def read_windows(state,diagnostics=None):
    row=state.source
    return mmml_windows.read_mmml_windows(1,row['game_assembly'],row['uiapi_rva'],diagnostics=diagnostics)


def replace_window_root(state, label):
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.il2cpp import parse_int
    o=state.o;off={k:parse_int(v) for k,v in _config()['offsets'].items()}
    window=state.source['fact']['windows'][0]['window']
    forest=o.ptr(window+off['Window.root']);elements=o.link(forest,'elements')
    values=o.ptr(elements+off['Dict.values']);keys=o.ptr(elements+off['Dict.keys'])
    count=o.integer(elements+off['Dict.count']);root=o.integer(window+off['Window.root_id'])
    ids=struct.unpack('<'+'I'*count,o.raw(keys+0x20,count*4))
    tag=o.integer(values+0x20+ids.index(root)*16)
    klass=state.source['klasses'][str(parse_int(_config()['semantic_model']['typeinfo_rva']))]
    names=o.ptr(o.ptr(klass+0xb8)+off['NameTable.strings'])
    original=o.ptr(names+0x20+tag*8);new=0x50000000
    state.put(new,'<Q',o.ptr(original));state.put(new+0x10,'<i',len(label))
    state.data.update({new+0x14+i:value for i,value in enumerate(label.encode('utf-16-le'))})
    state.put(names+0x20+tag*8,'<Q',new)
    return window,off


@pytest.mark.parametrize('fault',['none','cache_unknown','destroyed','ownership','changed'])
def test_closing_ordinary_window_preserves_complete_alert_observation(windows,monkeypatch,fault):
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.il2cpp import parse_int
    off={k:parse_int(v) for k,v in _config()['offsets'].items()}
    expected=copy.deepcopy(windows.source['fact']['windows'])
    assert not expected[0]['root_tag'].startswith('SystemAlert.')
    windows.put(expected[0]['window']+off['Window.closing'],'<B',1)
    expected[0]['closing']=True
    if fault=='changed':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**k:False)
    elif fault=='destroyed':windows.put(windows.o.ptr(expected[0]['window']+off['Window.scope'])+off['Scope.destroyed'],'<B',1)
    elif fault in {'cache_unknown','ownership'}:
        obj=windows.o.link(windows.o.link(expected[0]['window'],'RootUI'),'<RootObject>k__BackingField')
        if fault=='ownership':windows.put(windows.o.field(obj,'<UISystem>k__BackingField'),'<Q',0)
        else:windows.put(windows.o.ptr(windows.o.link(obj,'gameObject')+0x10)+0x57,'<B',255)
    result=read_windows(windows)
    if fault=='none':assert result['windows']==expected
    else:assert result is None


@pytest.mark.parametrize('label',[TAG,mmml_windows.FATAL_TAG,'SystemAlert.Unknown'])
def test_closing_alert_window_still_blocks_observation(windows,label):
    window,off=replace_window_root(windows,label)
    windows.put(window+off['Window.closing'],'<B',1)
    d={}
    assert read_windows(windows,d) is None and d['error']=='MMML window closing'


def test_current_raw_replay_resolves_all_windows_without_factory_or_pixels(windows):
    expected={k:v for k,v in windows.source['fact'].items() if k not in {'game_pid','process_identity'}}
    assert read_windows(windows)==expected
    assert len(expected['windows'])==12 and sum(row['visible'] for row in expected['windows'])==4
    assert not any(row['root_tag']==TAG for row in expected['windows'])


@pytest.mark.parametrize('visible',[False,True])
def test_declared_network_root_uses_actual_visibility_chain(windows,visible):
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.il2cpp import parse_int
    state=windows;o=state.o
    off={k:parse_int(v) for k,v in _config()['offsets'].items()}
    window=state.source['fact']['windows'][0]['window']
    forest=o.ptr(window+off['Window.root']);elements=o.link(forest,'elements')
    values=o.ptr(elements+off['Dict.values']);keys=o.ptr(elements+off['Dict.keys'])
    count=o.integer(elements+off['Dict.count']);root=o.integer(window+off['Window.root_id'])
    ids=struct.unpack('<'+'I'*count,o.raw(keys+0x20,count*4))
    tag=o.integer(values+0x20+ids.index(root)*16)
    klass=state.source['klasses'][str(parse_int(_config()['semantic_model']['typeinfo_rva']))]
    names=o.ptr(o.ptr(klass+0xb8)+off['NameTable.strings'])
    original=o.ptr(names+0x20+tag*8);new=0x50000000
    state.put(new,'<Q',o.ptr(original));state.put(new+0x10,'<i',len(TAG))
    state.data.update({new+0x14+i:value for i,value in enumerate(TAG.encode('utf-16-le'))})
    state.put(names+0x20+tag*8,'<Q',new)
    obj=o.link(o.link(window,'RootUI'),'<RootObject>k__BackingField')
    native=o.ptr(o.link(obj,'gameObject')+0x10)
    state.put(native+0x56,'<BB',visible,visible)
    row=read_windows(state)['windows'][0]
    assert row['root_tag']==TAG and row['visible'] is visible


@pytest.mark.parametrize('fault',['cache_unknown','cache_invalid','self_hidden','closing','destroyed','ownership',
                                 'root_missing','element_stride','duplicate_window','oversized','changed','uninitialized'])
def test_incomplete_window_snapshot_never_means_network_clear(windows,monkeypatch,fault):
    from mm_assist.memory.readers.facility_ui import _config
    from mm_assist.memory.il2cpp import parse_int
    state=windows;o=state.o;off={k:parse_int(v) for k,v in _config()['offsets'].items()}
    fact=state.source['fact'];window=fact['windows'][0]['window'];table=fact['identity'][2]
    obj=o.link(o.link(window,'RootUI'),'<RootObject>k__BackingField')
    native=o.ptr(o.link(obj,'gameObject')+0x10)
    if fault=='cache_unknown':state.put(native+0x57,'<B',255)
    elif fault=='cache_invalid':state.put(native+0x57,'<B',2)
    elif fault=='self_hidden':state.put(native+0x56,'<BB',0,1)
    elif fault=='closing':
        replace_window_root(state,TAG)
        state.put(window+off['Window.closing'],'<B',1)
    elif fault=='destroyed':state.put(o.ptr(window+off['Window.scope'])+off['Scope.destroyed'],'<B',1)
    elif fault=='ownership':state.put(o.field(obj,'<UISystem>k__BackingField'),'<Q',0)
    elif fault=='root_missing':state.put(window+off['Window.root_id'],'<i',-1)
    elif fault=='element_stride':
        elements=o.link(o.ptr(window+off['Window.root']),'elements')
        state.put(o.ptr(o.ptr(elements+off['Dict.values']))+0x100,'<i',8)
    elif fault=='duplicate_window':state.put(o.ptr(table+off['Dict.values'])+0x28,'<Q',window)
    elif fault=='oversized':state.put(table+off['Dict.count'],'<i',129)
    elif fault=='changed':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**k:False)
    elif fault=='uninitialized':state.put(o.field(fact['identity'][1],'<IsInitialized>k__BackingField'),'<B',0)
    assert read_windows(state) is None


@pytest.fixture
def observer(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/windows_20261208.json').read_text('utf8'))
    state=NS(fact=copy.deepcopy(source['fact']),error='')
    def read(**kw):
        kw['diagnostics']['error']=state.error
        return state.fact
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:NS(read_mmml_windows=read))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda hwnd:source['fact']['game_pid'])
    return state


@pytest.mark.parametrize('visible',[False,True])
def test_native_observation_needs_no_frame_and_binds_client_process(observer,visible):
    observer.fact['windows'].append({'root_tag':TAG,'visible':visible})
    assert network_unstable(None,win=NS(hwnd=123)) is visible


@pytest.mark.parametrize('fault',['missing','reader_busy','heap_read_busy','profile','diagnostic','error','identity',
                                 'pid','window','unknown_visible','wrong_caption'])
def test_unknown_native_state_cannot_be_reported_as_clear(observer,monkeypatch,fault):
    expected=FrameUnavailable
    if fault in {'missing','reader_busy','heap_read_busy'}:
        observer.fact=None;observer.error=fault
        if fault.endswith('busy'):expected=NativeReadBusy
    elif fault=='profile':observer.fact['profile']='network_retry'
    elif fault=='diagnostic':observer.fact['diagnostic_only']=True
    elif fault=='error':observer.fact['error']='changed'
    elif fault=='identity':observer.fact['process_identity']['verified']=False
    elif fault=='pid':observer.fact['game_pid']+=1
    elif fault=='window':monkeypatch.setattr(process,'pid_from_hwnd',lambda _:0)
    elif fault=='unknown_visible':observer.fact['windows'][0]['visible']=None
    elif fault=='wrong_caption':
        observer.fact['windows'].append({'root_tag':TAG+'Other','visible':True})
        assert network_unstable(None,win=NS(hwnd=123)) is False
        return
    with pytest.raises(expected):network_unstable(None,win=NS(hwnd=123))


def test_shared_reader_rejects_unverified_unity_build_before_window_offsets(monkeypatch):
    reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._pid=123;reader._ga=1
    reader._read_gate=threading.RLock()
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:{'build_id':'other'})
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:123)
    monkeypatch.setattr(mmml_windows,'read_mmml_windows',lambda *a,**k:pytest.fail('unsupported offsets read'))
    diagnostic={}
    assert reader.read_mmml_windows(diagnostics=diagnostic) is None
    assert diagnostic['error']=='unsupported_visibility_build'
    reader._h=None


@pytest.mark.parametrize('failure',['reader_busy','heap_read_busy','unavailable'])
def test_network_wait_retains_call_until_fresh_MMML_disappearance(waiting,observer,monkeypatch,failure):
    from mm_assist.life_plan import controller
    calls=[];w=waiting
    def read(**kw):
        if 2<=w.clock[0]<4:
            kw['diagnostics']['error']=failure
            return None
        return {**observer.fact,'windows':[{'root_tag':TAG,'visible':w.clock[0]<4}]}
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:NS(read_mmml_windows=read))
    monkeypatch.setattr('mm_assist.perception.network_toast.network_unstable',network_unstable)
    @w.m.guard_life_pump
    def work(*_):calls.append((w.clock[0],controller.get_controller().current.id))
    work(None,NS(hwnd=123))
    assert calls==[(4.,'p1')] and w.scans==pytest.approx([0.,2.,4.])
    assert controller.get_controller().running and not controller.get_controller().paused
