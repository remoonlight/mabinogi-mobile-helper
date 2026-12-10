import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import map_ui,ui_stack
from mm_assist.memory.readers.button_hits import load_config,overlay_rect
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.nav import map_atlas
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def place(monkeypatch):
    directory=Path(__file__).parent/'fixtures/prefab_controls'
    source=json.loads((directory/'map_place_current_20261208.json').read_text('utf8'))
    types=json.loads((directory/'map_markers_types_20261208.json').read_text('utf8'))
    assert source['source']==source['source_after']=='1ffe4b9ca9ab56fe'
    assert source['same_map'] and source['same_process'] and source['window_unchanged']
    assert source['stop_before']==source['stop_after'] and source['input_count']==source['screenshots']==0
    assert types['process_identity']==source['before']['process_identity']
    snapshot=source['snapshots'][0];assert snapshot['validations']==[True]
    data={}
    for row in snapshot['fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError as exc:
            if size==4096:return None
            raise AssertionError(f'unrecorded field {address:#x}/{size}') from exc
    def put(address,fmt,*values):
        data.update({address+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(map_ui,'resolve_klass',lambda *a:types['uiapi_class'])
    fact=source['samples'][0]['fact']
    return NS(source=source,fact=fact,put=put,o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3)))


def replay(state,diagnostics=None,**options):
    return map_ui.read_map_marker(1,0,0,1920,1440,stacking=state.fact['identity'][0],
        map_identity=state.fact['map_identity'],budget_s=3,diagnostics=diagnostics,pan=True,
        offsets={k:parse_int(v) for k,v in ui_stack._cfg()['offsets'].items()},**options)


def test_actual_continent_place_replays_type_title_narrow_exclusion_and_client_point(place):
    diagnostics={};fact=replay(place,diagnostics,place='杜巴頓')
    assert fact,diagnostics
    expected={k:v for k,v in place.fact.items() if k not in {'game_pid','process_identity'}}
    expected['pan']['following_player']=False
    assert fact==expected
    assert fact['location_type']==3 and fact['place_name']=='杜巴頓' and 'npc_sheet_id' not in fact
    x,y,w,h=fact['buttons']['杜巴頓']['rect']
    assert (round(x+w/2),round(y+h/2))==(906,720)
    assert any(0<r[2]<4 for r in fact['pan']['blockers'])
    assert map_atlas._map_pan_step(fact,WindowInfo(**place.source['window'])) is None


def test_current_emain_continent_marker_replays_the_usable_bottom_edge_point(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/map_place_edge_20261209.json').read_text('utf8'))
    assert source['snapshots'][0]['validations']==[True] and source['input_count']==0
    data={}
    for row in source['snapshots'][0]['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(map_ui,'resolve_klass',lambda *a:source['uiapi_klass'])
    expected={k:v for k,v in source['fact'].items() if k not in ('game_pid','process_identity')}
    fact=map_ui.read_map_marker(1,0,0,1920,1440,stacking=expected['identity'][0],
        map_identity=expected['map_identity'],place='杜巴頓',pan=True,budget_s=3,
        offsets={k:parse_int(v) for k,v in ui_stack._cfg()['offsets'].items()})
    assert fact==expected
    x,y,w,h=fact['buttons']['杜巴頓']['rect']
    assert fact['buttons']['杜巴頓']['usable'] and (round(x+w/2),round(y+h/2))==(960,1317)


@pytest.mark.parametrize('options',[{}, {'npc':'杜巴頓'}, {'npc':'奈麗絲','place':'杜巴頓'}, {'place':'不存在的城镇'}])
def test_marker_kind_and_target_must_match_the_actual_named_location(place,options):
    assert replay(place,**options) is None


@pytest.mark.parametrize('fault',['location_type','hidden','wrong_slot','wrong_canvas','snapshot'])
def test_place_geometry_never_publishes_a_changed_or_unbound_target(place,monkeypatch,fault):
    o=place.o;put=place.put;identity=place.fact['identity'];data,control,slot=identity[-3:]
    if fault=='location_type':put(o.field(o.link(data,'LocationDetailControlData'),'MapLocationType'),'<i',7)
    elif fault=='hidden':put(o.field(control,'show'),'<B',0)
    elif fault=='wrong_slot':put(o.field(o.link(control,'Kind'),'uiSlot'),'<Q',control)
    elif fault=='wrong_canvas':
        label=o.link(slot,'<NameText>k__BackingField');put(label+load_config()['offsets']['Graphic.m_Canvas'],'<Q',0)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    assert replay(place,place='杜巴頓') is None


def test_narrow_map_area_is_retained_for_exclusion_without_relaxing_default_button_size(place):
    o=place.o
    identity=place.fact['identity'];canvas=place.fact['buttons']['杜巴頓']['canvas']
    pool=o.link(identity[4],'MapMarkerPool');table=o.link(pool,'activeControls')
    from mm_assist.memory.readers.repair_intro import _inherited_field
    values=o.ptr(_inherited_field(o,table,'values'));found=False
    for i in range(o.integer(_inherited_field(o,table,'count'))):
        control=o.ptr(values+0x28+16*i);slot=o.link(control,'uiSlot');areas=o.link(slot,'<ClickableAreas>k__BackingField')
        for j in range(o.integer(areas+0x18)):
            rt=o.ptr(areas+0x20+8*j)
            rect=overlay_rect(o.snapshot,rt,canvas,1920,1440,allow_outside=True,min_size=0)
            if rect is not None and min(rect[2:])<4:
                assert overlay_rect(o.snapshot,rt,canvas,1920,1440,allow_outside=True) is None
                found=True
    assert found
