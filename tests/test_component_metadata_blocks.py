import copy
import struct
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import hud_icons,system_containers,ui_stack
from test_hud_owner import arena


@pytest.fixture
def current(monkeypatch):
    source,owner,o,put=arena(monkeypatch)
    snapshots=[];factory=hud_icons.MemorySnapshot
    def capture(*args,**kwargs):
        snapshot=factory(*args,**kwargs);snapshots.append(snapshot);return snapshot
    monkeypatch.setattr(hud_icons,'MemorySnapshot',capture)
    return NS(source=source,owner=owner,o=o,put=put,snapshots=snapshots,cache={})


def read(current):
    return hud_icons.read_hud_ui(1,current.source['ga'],current.owner._priority['FrameworkSingleton'],
        1920,1440,metadata=current.cache,budget_s=3)


def coverage(snapshot):
    result=[]
    for address,size in sorted(snapshot.checked):
        if result and address<=result[-1][1]:result[-1][1]=max(result[-1][1],address+size)
        else:result.append([address,address+size])
    return result


def test_warm_packed_metadata_rechecks_exactly_the_same_bytes_as_cold_parse(current):
    first=read(current);second=read(current)
    assert first and first==second
    assert coverage(current.snapshots[0])==coverage(current.snapshots[1])
    assert len(current.snapshots[1].checked)<len(current.snapshots[0].checked)/2


def unselected(current):
    o=current.o
    for key,(entries,rows,labels) in current.cache.items():
        owner,table,count,wanted=key
        for i in range(count):
            address=table+32*i;label=o.ptr(address)
            if o.cstring(label) not in wanted:return address,label,entries
    pytest.fail('capture has no unselected metadata')


def test_warm_metadata_cannot_hide_new_duplicate_selected_field(current):
    assert read(current)
    address,label,entries=unselected(current)
    target=next(iter(entries.values()))
    current.put(address,'<Q',target[3])
    assert read(current) is None


def test_coherent_unselected_name_change_reparses_without_losing_current_buttons(current):
    before=read(current);cached=current.cache.copy()
    address,label,entries=unselected(current)
    current.put(label,'<B',ord('X') if current.o.raw(label,1)!=b'X' else ord('Y'))
    after=read(current)
    assert before and after==before
    assert current.cache!=cached


def test_current_button_state_is_not_cached_with_metadata(current):
    assert read(current)['buttons']['背包']['usable']
    source=current.source['frame']['icons'][0]
    current.put(current.o.field(int(source['button'],16),'enabled'),'<B',0)
    assert read(current)['buttons']['背包']['usable'] is False


def test_wanted_component_sets_keep_distinct_current_object_bindings(current):
    config=current.owner._priority['FrameworkSingleton'];cache={};values=[]
    for name in ['InventoryButtonUIComponent','MainMenuButtonUIComponent','InventoryButtonUIComponent']:
        snapshot=hud_icons.MemorySnapshot(1,deadline=time.perf_counter()+3)
        owned,_=system_containers.current_entity_components(snapshot,current.source['ga'],config,{name},metadata=cache)
        assert snapshot.validate()
        assert set(owned)=={name} and len(owned[name])==1
        values.append(owned[name][0])
    assert values[0]==values[2] and values[0]!=values[1]


@pytest.fixture
def shared(current,monkeypatch):
    state=NS(identity=copy.deepcopy(current.source['identity']),reads=0,close_at=0)
    reader=ui_stack.Il2CppUiStackReader()
    reader._h=1;reader._pid=state.identity['pid'];reader._ga=current.source['ga']
    def identity(*args):
        state.reads+=1
        if state.reads==state.close_at:
            reader.close();reader._h=1;reader._pid=state.identity['pid'];reader._ga=current.source['ga']
        return copy.deepcopy(state.identity)
    monkeypatch.setattr(ui_stack,'read_identity',identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:state.identity['pid'])
    monkeypatch.setattr(ui_stack,'close_handle',lambda *a:None)
    state.reader=reader
    yield state
    reader.close()


def test_shared_hud_cache_reuses_metadata_but_returns_current_controls(shared,current):
    first=shared.reader.read_hud_ui(1920,1440)
    cache=shared.reader._hud_metadata.copy()
    second=shared.reader.read_hud_ui(1920,1440)
    assert first and first==second and cache
    assert all(value is shared.reader._hud_metadata[key] for key,value in cache.items())
    source=current.source['frame']['icons'][0]
    current.put(current.o.field(int(source['button'],16),'enabled'),'<B',0)
    assert shared.reader.read_hud_ui(1920,1440)['buttons']['背包']['usable'] is False


def test_close_reopen_same_handle_values_cannot_publish_or_commit_old_read(shared):
    shared.close_at=2
    assert shared.reader.read_hud_ui(1920,1440) is None
    assert shared.reader._hud_owner is None and not shared.reader._hud_metadata
    assert shared.reader.read_hud_ui(1920,1440)


def test_new_process_identity_does_not_reuse_old_metadata_cache(shared):
    assert shared.reader.read_hud_ui(1920,1440)
    before=shared.reader._hud_metadata.copy();old_key=shared.reader._hud_owner
    shared.identity['birth']+=1
    assert shared.reader.read_hud_ui(1920,1440)
    assert shared.reader._hud_owner!=old_key
    assert not any(value is old for value in shared.reader._hud_metadata.values() for old in before.values())


def test_failed_snapshot_does_not_commit_candidate_metadata(shared,monkeypatch):
    monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    assert shared.reader.read_hud_ui(1920,1440) is None
    assert shared.reader._hud_owner is None and not shared.reader._hud_metadata


@pytest.mark.parametrize('layout',[[(0,32),(32,32),(16,16)],[(0,32),(33,32),(40,160)],
    [(i*80,160) for i in range(500)]])
def test_packed_blocks_preserve_exact_byte_union_with_gaps_overlap_and_size_limit(layout):
    data=bytes((i*17)%256 for i in range(41000))
    fields=[(0x10000+offset,data[offset:offset+size]) for offset,size in layout]
    packed=system_containers._metadata_blocks(fields)
    expected={address+i:value for address,raw in fields for i,value in enumerate(raw)}
    actual={address+i:value for address,raw in packed for i,value in enumerate(raw)}
    assert actual==expected
    assert all(0<len(raw)<=32768 for address,raw in packed)


def test_conflicting_overlapping_metadata_cannot_be_compiled():
    with pytest.raises(ValueError,match='metadata overlap changed'):
        system_containers._metadata_blocks([(0x10000,b'abcdef'),(0x10003,b'XYZ')])
