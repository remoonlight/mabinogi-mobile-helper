import json
import struct
import time
from pathlib import Path

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import position,system_containers
from mm_assist.memory.readers.living_skill_ui import _Objects


def arena(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/current_position_20261206.json').read_text(encoding='utf8'))
    memory={}
    for row in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in memory or memory[address]==value
            memory[address]=value
    def read(h,address,size):
        try:return bytes(memory[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):memory.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    o=_Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10))
    identity=source['process_identity'];pid=identity['pid'];ga=identity['module_base']
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(position,'find_game_pid',lambda **k:pid)
    monkeypatch.setattr(position,'open_process',lambda *a:1)
    monkeypatch.setattr(position,'close_handle',lambda *a:None)
    monkeypatch.setattr(position,'read_identity',lambda *a:dict(identity))
    monkeypatch.setattr(position,'module_base',lambda *a:ga)
    monkeypatch.setattr(system_containers,'resolve_klass',lambda *a:o.ptr(source['framework']))
    monkeypatch.setattr(position,'read_ptr',lambda h,a:struct.unpack('<Q',read(h,a,8))[0],raising=False)
    monkeypatch.setattr(position,'read_u8',lambda h,a:read(h,a,1)[0],raising=False)
    reader=position.Il2CppPositionReader();reader._h=1;reader._pid=pid;reader._ga=ga
    monkeypatch.setattr(reader,'schedule_resolve',lambda **k:None)
    return source,o,put,reader


def test_current_actor_overrides_same_class_ghost_seed(monkeypatch):
    source,o,_,reader=arena(monkeypatch)
    ghost=source['seeds']['inaccurate']['object']
    reader._obj={'inaccurate':ghost};reader._klasses={'inaccurate':o.ptr(ghost)}
    actual=reader.read(allow_scan=False)
    assert actual is not None
    assert (actual.x,actual.y)==pytest.approx((154.88693237304688,112.7542495727539))
    assert actual.addr==source['components']['MapComponent']['object']+16
    assert actual.source=='map_component' and actual.sc_addr==source['containers']


@pytest.mark.parametrize('change',['invalid_boolean','wrong_type','mismatched_sources','no_actor'])
def test_current_position_never_returns_cached_value_on_invalid_binding(monkeypatch,change):
    source,o,put,reader=arena(monkeypatch)
    assert reader.read(allow_scan=False) is not None
    coarse=source['components']['ControlObjectLocationInaccurateUpTo1mComponent']['object']
    map_object=source['components']['MapComponent']['object']
    if change=='invalid_boolean':put(o.field(coarse,'hasControlObject'),'<B',128)
    elif change=='no_actor':put(o.field(coarse,'hasControlObject'),'<B',0)
    elif change=='wrong_type':put(map_object,'<Q',o.ptr(coarse))
    else:put(map_object+16,'<f',1000.)
    assert reader.read(allow_scan=False) is None


def test_fresh_values_and_reload_keep_current_binding(monkeypatch):
    source,o,put,reader=arena(monkeypatch)
    assert reader.read(allow_scan=False) is not None
    for name,row in source['components'].items():
        if name=='MapComponent':put(row['object']+16,'<ff',156.,115.)
        elif name=='ControlObjectLocationInaccurateUpTo1mComponent':put(row['object']+16,'<ff',156.,115.)
        elif name=='ControlObjectTransformComponent':put(row['object']+16,'<fff',156.,12.,115.)
    result=reader.read(allow_scan=False)
    assert (result.x,result.y)==(156.,115.)
    reader.close();assert reader.read() is None
    reader.reload();result=reader.read(force_rescan=True)
    assert (result.x,result.y)==(156.,115.)


@pytest.mark.parametrize('change',['identity','selected_pid'])
def test_late_process_change_discards_coordinate(monkeypatch,change):
    source,_,_,reader=arena(monkeypatch);calls=[];identity=source['process_identity']
    if change=='identity':
        def changed(*a):
            calls.append(1)
            return {**identity,'birth':identity['birth']+(len(calls)>1)}
        monkeypatch.setattr(position,'read_identity',changed)
    else:
        def changed(**k):
            calls.append(1)
            return identity['pid']+(len(calls)>1)
        monkeypatch.setattr(position,'find_game_pid',changed)
    assert reader.read(allow_scan=False) is None and reader._h is None


def test_facade_reload_reopens_and_publishes_exact_xz(monkeypatch,tmp_path):
    from mm_assist.memory.readers.mem_position import MemPositionReader
    from mm_assist.perception.state_ui import build_state_ui_payload
    from types import SimpleNamespace as NS
    _,_,_,reader=arena(monkeypatch)
    facade=MemPositionReader(tmp_path/'no_fixed.json');facade._il2cpp=reader
    facade.reload();value=facade.read(allow_scan=False)
    assert value is not None and value.source=='map_component'
    payload=build_state_ui_payload(NS(mem_xy=value.as_xy(),mem_source=value.source),None,pid=123)
    assert payload['mem_xy']==value.as_xy() and payload['mem_source']=='map_component'
