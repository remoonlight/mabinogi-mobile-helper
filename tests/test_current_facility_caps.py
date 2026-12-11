import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process, component_hints
from mm_assist.memory.readers import facility_queue as fq, system_containers, living_skill_ui


@pytest.fixture
def cap_memory(monkeypatch):
    source = json.loads((Path(__file__).parent/'fixtures/facility_caps_current_20261211.json').read_bytes())
    data = {}
    for snap in source['snapshots']:
        for row in snap['fields']:
            for index,value in enumerate(bytes.fromhex(row['hex'])):
                address = row['address']+index
                assert address not in data or data[address] == value
                data[address] = value
    def read(h, address, size):
        try:
            return bytes(data[address+i] for i in range(size))
        except KeyError:
            return None
    def write(address, fmt, value):
        for index,byte in enumerate(struct.pack(fmt, value)):
            data[address+index] = byte
    monkeypatch.setattr(fq, '_cfg', lambda: source['config'])
    monkeypatch.setattr(fq, 'module_base', lambda *a: source['ga'])
    monkeypatch.setattr(fq, 'read_mem', read)
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(fq, 'resolve_klass', lambda h,ga,rva: source['resolved'][str(rva)])
    monkeypatch.setattr(system_containers, 'resolve_klass', lambda h,ga,rva: source['resolved'][str(rva)])
    monkeypatch.setattr(living_skill_ui, '_FIELD_LAYOUT_CACHE', {}, raising=False)
    monkeypatch.setattr(fq, 'scan_klass_objects', lambda *a,**k: pytest.fail('capacity must not heap scan'))
    from mm_assist.memory.readers.ui_tree import load_priority,default_priority_path
    from mm_assist.memory.readers.living_skill_ui import _Objects
    snap = process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+2)
    _,components,_ = system_containers.current_components(snap,source['ga'],
        load_priority(default_priority_path())['FrameworkSingleton'],('AlteringFacilityQueueComponent',))
    comp = components['AlteringFacilityQueueComponent']
    off = {k:int(v,0) for k,v in source['config']['offsets'].items()}
    o = _Objects(snap)
    dictionary = o.ptr(comp+off['AlteringFacilityQueueComponent.queueCapacities'])
    return NS(source=source, write=write, comp=comp, off=off, dictionary=dictionary,
              keys=o.ptr(dictionary+off['MMDictionary.keys']), values=o.ptr(dictionary+off['MMDictionary.values']),
              observe=lambda: fq.read_facility_slot_caps(1, source['before']['pid']))


@pytest.mark.parametrize('fault', ['missing','changed','aliased_arrays'])
def test_current_capacity_binding_failure_does_not_guess_six(cap_memory, monkeypatch, fault):
    m = cap_memory
    if fault == 'missing':
        m.write(m.comp,'<Q',0)
    elif fault == 'aliased_arrays':
        m.write(m.dictionary+m.off['MMDictionary.values'],'<Q',m.keys)
    else:
        original = process.MemorySnapshot.validate
        def changed(snapshot, diagnostics=None):
            m.write(m.values+m.off['Il2CppArray.vector'],'<i',8)
            return original(snapshot,diagnostics)
        monkeypatch.setattr(process.MemorySnapshot,'validate',changed)
    assert m.observe() is None


def test_snapshot_warmup_needs_only_hints_still_used_by_readers(monkeypatch,tmp_path):
    (tmp_path/'logs').mkdir()
    (tmp_path/'logs/life_component_hints.json').write_text(json.dumps(
        {'pid':7,'birth':'current','components':{'facilities':0x10000}}))
    monkeypatch.setattr(component_hints,'ROOT',tmp_path)
    monkeypatch.setattr(component_hints,'_birth',lambda pid:'current')
    monkeypatch.setattr(component_hints.subprocess,'run',lambda *a,**k:pytest.fail('bag address hint is obsolete'))
    assert component_hints.prepare_hints(7)
