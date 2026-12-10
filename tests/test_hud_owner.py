import json,struct,time
import threading
from pathlib import Path
from contextlib import contextmanager
from dataclasses import replace

import pytest
from mm_assist.memory import process
from mm_assist.memory.readers import hud_icons,system_containers
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.perception.ui_fine import summarize_hud_icons

FIXTURE=Path(__file__).parent/'fixtures/prefab_controls/hud_owner_20261207.json'


def arena(monkeypatch):
    sampled_at=time.perf_counter()
    monkeypatch.setattr(time,'perf_counter',lambda:sampled_at)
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
    def snapshot(*a,**kw):return process.MemorySnapshot(1,reader=read,deadline=kw.get('deadline',time.perf_counter()+3))
    monkeypatch.setattr(hud_icons,'MemorySnapshot',snapshot)
    monkeypatch.setattr(hud_icons,'read_identity',lambda *a:source['identity'])
    monkeypatch.setattr(hud_icons,'find_game_pid',lambda:source['identity']['pid'])
    monkeypatch.setattr(system_containers,'resolve_klass',lambda *a:source['framework_klass'])
    monkeypatch.setattr(process,'close_handle',lambda *a:None)
    reader=hud_icons.Il2CppHudMainIconsReader();reader._h=1;reader._pid=source['identity']['pid'];reader._ga=source['ga']
    monkeypatch.setattr(reader,'_ensure',lambda:True)
    return source,reader,_Objects(snapshot()),put


def test_real_current_hud_has_four_bound_client_rectangles_without_heap(monkeypatch):
    from mm_assist.memory import il2cpp
    monkeypatch.setattr(il2cpp,'scan_klass_objects',lambda *a,**kw:pytest.fail('HUD used heap scan'))
    source,reader,o,put=arena(monkeypatch);frame=reader.capture(max_wall_s=3)
    assert frame and len(frame.icons)==4
    expected=source['frame'].copy();expected['age_ms']=frame.to_dict()['age_ms']
    assert frame.to_dict()==expected
    assert all(row.rect.space=='client' and row.usable is True for row in frame.icons)
    menu=frame.icons[1].rect
    assert menu.y==0 and menu.h==pytest.approx(116.399976,abs=.001)
    summary=summarize_hud_icons(frame)
    assert summary.inventory.show_ok and summary.menu_esc.show_ok and summary.left_bottom.show_ok


def test_duplicate_control_candidates_do_not_authorize_a_hud_entry(monkeypatch):
    source,reader,o,put=arena(monkeypatch);frame=reader.capture(max_wall_s=3)
    frame.icons.append(replace(frame.icons[0],address=frame.icons[0].address+16))
    summary=summarize_hud_icons(frame)
    assert summary.inventory is None and summary.menu_esc.show_ok
    assert 'duplicate_inventory' in summary.errors


@pytest.mark.parametrize('fault',['blocked','disabled','cannot_execute','inactive','modular_hidden'])
def test_current_hud_usability_and_parent_visibility_reach_consumer(monkeypatch,fault):
    source,reader,o,put=arena(monkeypatch);row=source['frame']['icons'][0];component=int(row['address'],16);button=int(row['button'],16)
    if fault=='blocked':put(o.field(component,'blockButtonInput'),'<B',1)
    elif fault=='disabled':put(o.field(button,'enabled'),'<B',0)
    elif fault=='cannot_execute':put(o.field(button,'canExecuteNullable'),'<BB',1,0)
    elif fault=='modular_hidden':put(o.field(component,'isMainHudModularUIVisible'),'<B',0)
    else:
        graphic=o.ptr(o.link(button,'<RaycastTarget>k__BackingField')+0x28)
        put(o.ptr(graphic+reader._btn_cfg['offsets']['UnityObject.m_CachedPtr'])+reader._btn_cfg['offsets']['NativeBehaviour.active'],'<B',0)
    frame=reader.capture(max_wall_s=3);assert frame and frame.icons[0].usable is False
    summary=summarize_hud_icons(frame);assert not summary.inventory.show_ok
    if fault in ('inactive','modular_hidden'):assert summary.inventory.is_hide and frame.icons[0].rect is None


@pytest.mark.parametrize('fault',['invalid_bool','state_binding','ray_binding','dirty_layout'])
def test_invalid_or_changed_hud_binding_is_unknown(monkeypatch,fault):
    source,reader,o,put=arena(monkeypatch);row=source['frame']['icons'][0];component=int(row['address'],16);button=int(row['button'],16)
    if fault=='invalid_bool':put(o.field(component,'isMainHudModularUIVisible'),'<B',0x80)
    elif fault=='state_binding':put(o.field(component,'buttonState'),'<i',2)
    elif fault=='ray_binding':put(o.link(button,'<RaycastTarget>k__BackingField')+0x28,'<Q',component)
    else:
        off=reader._btn_cfg['offsets'];graphic=o.ptr(o.link(button,'<RaycastTarget>k__BackingField')+0x28)
        transform=o.ptr(graphic+off['Graphic.m_RectTransform']);native=o.ptr(transform+off['UnityObject.m_CachedPtr'])
        put(native+off['Transform.rect_dirty'],'<B',1)
    assert reader.capture(max_wall_s=3) is None


@pytest.mark.parametrize('box',[[0.,0.,3000.,20.],[2000.,0.,40.,40.]])
def test_oversized_or_fully_outside_graphic_never_produces_a_client_point(monkeypatch,box):
    source,reader,o,put=arena(monkeypatch)
    monkeypatch.setattr(hud_icons,'overlay_rect',lambda *a,**kw:box)
    assert reader.capture(max_wall_s=3) is None


def test_metadata_cache_is_revalidated_and_not_committed_after_change(monkeypatch):
    source,reader,o,put=arena(monkeypatch);assert reader.capture(need_rect=False,max_wall_s=3)
    cache=reader._owner_metadata.copy();key=reader._owner_key
    entries=next(value[0] for value in cache.values() if 'SingularEntity' in value[0]);entry=entries['SingularEntity']
    put(entry[1]+16,'<Q',0)
    assert reader.capture(need_rect=False,max_wall_s=3) is None
    assert reader._owner_key==key and reader._owner_metadata==cache


@pytest.mark.parametrize('fault',['snapshot','birth','selected_pid'])
def test_old_hud_result_is_not_published_after_snapshot_or_process_change(monkeypatch,fault):
    source,reader,o,put=arena(monkeypatch)
    if fault=='snapshot':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    elif fault=='birth':
        identity=source['identity'];calls=iter([identity,{**identity,'birth':identity['birth']+1}])
        monkeypatch.setattr(hud_icons,'read_identity',lambda *a:next(calls))
    else:
        calls=iter([reader._pid,reader._pid+1]);monkeypatch.setattr(hud_icons,'find_game_pid',lambda:next(calls))
    assert reader.capture(max_wall_s=3) is None and reader._owner_key is None and not reader._owner_metadata


def test_close_during_validation_discards_cache_and_next_capture_rebinds(monkeypatch):
    source,reader,o,put=arena(monkeypatch);validate=process.MemorySnapshot.validate
    def closed(snapshot,*a,**kw):
        result=validate(snapshot,*a,**kw);reader.close();return result
    monkeypatch.setattr(process.MemorySnapshot,'validate',closed)
    assert reader.capture(max_wall_s=3) is None and reader._h is None and reader._owner_key is None
    monkeypatch.setattr(process.MemorySnapshot,'validate',validate);reader._h=2
    assert reader.capture(max_wall_s=3) and reader._owner_key[0][0]==2


def test_close_during_final_identity_check_cannot_publish_a_late_frame(monkeypatch):
    source,reader,o,put=arena(monkeypatch);calls=[];entered=threading.Event();release=threading.Event();results=[]
    def identity(*a):
        calls.append(True)
        if len(calls)==2:
            entered.set();assert release.wait(5)
        return source['identity']
    monkeypatch.setattr(hud_icons,'read_identity',identity)
    worker=threading.Thread(target=lambda:results.append(reader.capture(max_wall_s=10)))
    worker.start()
    try:
        assert entered.wait(5);reader.close()
    finally:
        release.set();worker.join(5)
    assert not worker.is_alive() and results==[None]
    assert reader._owner_key is None and not reader._owner_metadata


def test_busy_reader_or_expired_budget_does_not_attach_or_spawn(monkeypatch):
    source,reader,o,put=arena(monkeypatch)
    monkeypatch.setattr(reader,'_ensure',lambda:pytest.fail('busy/expired reader attached'))
    reader._read_gate.acquire()
    try:assert reader.capture(max_wall_s=3) is None
    finally:reader._read_gate.release()
    assert reader.capture(max_wall_s=0) is None
    @contextmanager
    def busy(**kw):yield False
    monkeypatch.setattr(hud_icons,'ui_memory_read_slot',busy)
    assert reader.capture(max_wall_s=3) is None
