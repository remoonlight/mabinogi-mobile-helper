import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import map_ui,ui_stack,living_skill_ui
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.nav import map_atlas
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def geometry(monkeypatch):
    directory=Path(__file__).parent/'fixtures/prefab_controls'
    source=json.loads((directory/'map_marker_current_20261208.json').read_text('utf8'))
    metadata=json.loads((directory/'map_markers_types_20261208.json').read_text('utf8'))
    assert metadata['valid'] and metadata['process_identity']==source['before']['process_identity']
    data={}
    for row in source['snapshots'][0]['fields']:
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
    monkeypatch.setattr(map_ui,'resolve_klass',lambda *a:metadata['uiapi_class'])
    identity=source['fact']['identity']
    return NS(source=source,put=put,o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3)),
              stacking=identity[0],identity=identity)


def replay(geometry,diagnostics=None):
    return map_ui.read_map_marker(1,0,0,1920,1440,stacking=geometry.stacking,
        map_identity=geometry.source['fact']['map_identity'],npc='奈麗絲',
        offsets={k:parse_int(v) for k,v in ui_stack._cfg()['offsets'].items()},
        budget_s=3,diagnostics=diagnostics)


def test_current_native_marker_replays_actual_owner_geometry_and_point(geometry):
    diagnostics={};fact=replay(geometry,diagnostics)
    assert fact,diagnostics
    assert fact['npc_sheet_id']==298166348
    assert fact['buttons']['奈麗絲']['usable']
    expected={k:v for k,v in geometry.source['fact'].items() if k not in {'game_pid','process_identity'}}
    assert fact==expected
    rect=fact['buttons']['奈麗絲']['rect']
    assert (round(rect[0]+rect[2]/2),round(rect[1]+rect[3]/2))==(1084,591)


@pytest.mark.parametrize('fault',['loading','touch_owner','touch_disabled','raycast_disabled','target_hidden',
    'wrong_sheet','wrong_slot','wrong_stride','wrong_count','duplicate','covered','snapshot',
    'location_type','map_unregistered','scope_destroyed'])
def test_marker_geometry_and_binding_faults_never_return_usable_point(geometry,monkeypatch,fault):
    source=geometry.source;o=geometry.o;put=geometry.put
    identity=geometry.identity;control=identity[12];model=identity[11]
    if fault=='loading':put(o.field(identity[7],'<IsLoadingMap>k__BackingField'),'<B',1)
    elif fault=='map_unregistered':put(o.field(identity[1],'isRegisteredAsStackingListener'),'<B',0)
    elif fault=='scope_destroyed':
        put(identity[3]+parse_int(ui_stack._cfg()['offsets']['UIResourceScope.isDestroyed']),'<B',1)
    elif fault=='touch_owner':put(o.field(identity[10],'mapImageUI'),'<Q',control)
    elif fault=='target_hidden':put(o.field(control,'show'),'<B',0)
    elif fault=='wrong_sheet':
        detail=o.link(model,'LocationDetailControlData');npc=o.link(detail,'<NpcData>k__BackingField')
        put(o.field(npc,'NPCSheetId'),'<i',0)
    elif fault=='location_type':put(o.field(o.link(model,'LocationDetailControlData'),'MapLocationType'),'<i',6)
    elif fault=='wrong_slot':put(o.field(o.link(control,'Kind'),'uiSlot'),'<Q',control)
    elif fault=='wrong_stride':
        from mm_assist.memory.readers.repair_intro import _inherited_field
        values=o.ptr(_inherited_field(o,identity[6],'values'));put(o.ptr(values)+0x100,'<i',8)
    elif fault=='wrong_count':
        from mm_assist.memory.readers.repair_intro import _inherited_field
        put(_inherited_field(o,identity[6],'count'),'<i',2049)
    elif fault=='duplicate':
        from mm_assist.memory.readers.repair_intro import _inherited_field
        keys=o.ptr(_inherited_field(o,identity[6],'keys'));put(keys+0x20,'<Q',model)
    elif fault=='covered':monkeypatch.setattr(living_skill_ui,'_ui_instances',lambda *a,**kw:(geometry.stacking,{'Popup':1}))
    elif fault=='snapshot':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    else:
        from mm_assist.memory.readers.button_hits import load_config
        off=load_config()['offsets'];graphic=source['fact']['buttons']['奈麗絲']['graphic']
        address=o.ptr(graphic+0x10)+off['NativeBehaviour.active'] if fault=='touch_disabled' else graphic+off['Graphic.m_RaycastTarget']
        put(address,'<B',0)
    fact=replay(geometry)
    assert fact is None or not fact['buttons']['奈麗絲']['usable']


@pytest.fixture
def navigation(geometry,monkeypatch):
    source=geometry.source;identity=source['before']['process_identity'];state=NS(fault='',stacks=0)
    reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._pid=identity['pid'];reader._ga=identity['module_base']
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:identity['pid'])
    monkeypatch.setattr(reader,'_names_from_players',lambda:([],geometry.stacking))
    monkeypatch.setattr(reader,'_active_map_listener',lambda *a:tuple(source['before']['map_identity']))
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda *a:0 if state.fault=='pid' else identity['pid'])
    def stack(**kwargs):
        state.stacks+=1;names=copy.deepcopy(source['before']['names'])
        if state.fault=='covered':names.extend(['MapLocationPanelUIState','MapLocationPanelUIInstance'])
        return ui_stack.UiStackSnap(ready=True,names=names,map_identity=tuple(source['before']['map_identity']),
            map_view=copy.deepcopy(source['before']['map_view']),process_identity=identity,
            sampled_ts=time.time()+(-10 if state.fault=='stale' else 0))
    monkeypatch.setattr(reader,'read',stack)
    for provider in ['mm_assist.platform.match.match_template']:
        monkeypatch.setattr(provider,lambda *a,**kw:pytest.fail('marker used image/OCR'))
    yield state
    reader._h=None


def test_registered_portrait_consumes_paired_native_geometry_without_frame(navigation):
    hit=map_atlas.registered_nerys_avatar(None,WindowInfo(123,'offline',0,0,1920,1440))
    assert hit and hit.kind=='native'
    assert (round(hit.nx*1920),round(hit.ny*1440))==(1084,591)
    assert navigation.stacks==2


@pytest.mark.parametrize('fault',['pid','covered','stale'])
def test_portrait_rejects_mismatched_window_card_overlay_or_stale_map(navigation,fault):
    navigation.fault=fault
    assert map_atlas.registered_nerys_avatar(None,WindowInfo(123,'offline',0,0,1920,1440)) is None


@pytest.mark.parametrize('fault',['offscreen','overlapping_marker'])
def test_target_outside_viewport_or_covered_by_another_marker_is_not_clickable(geometry,monkeypatch,fault):
    from mm_assist.memory.readers import button_hits
    source=geometry.source;o=geometry.o;slot=geometry.identity[13]
    areas=o.link(slot,'<ClickableAreas>k__BackingField')
    target={o.ptr(areas+0x20+8*i) for i in range(o.integer(areas+0x18))}
    original=button_hits.overlay_rect;first=source['fact']['rectangles'][0];last=source['fact']['rectangles'][-1]
    def altered(snapshot,transform,canvas,width,height,**kwargs):
        rect=original(snapshot,transform,canvas,width,height,**kwargs)
        if transform in target and fault=='offscreen':return [rect[0]+width*2,*rect[1:]]
        if transform not in target and fault=='overlapping_marker' and rect[2]<width/2:
            return [first[0],first[1],first[2],last[1]+last[3]-first[1]]
        return rect
    monkeypatch.setattr(button_hits,'overlay_rect',altered)
    assert replay(geometry)['buttons']['奈麗絲']['usable'] is False


def test_marker_moves_between_paired_observations_without_click(navigation,monkeypatch):
    reader=ui_stack.shared_ui_stack_reader();original=reader.read_map_marker_ui;calls=[]
    def moving(*args,**kwargs):
        fact=original(*args,**kwargs);calls.append(fact)
        if len(calls)==2:fact['buttons']['奈麗絲']['rect'][0]+=1
        return fact
    monkeypatch.setattr(reader,'read_map_marker_ui',moving)
    assert map_atlas.registered_nerys_avatar(None,WindowInfo(123,'offline',0,0,1920,1440)) is None
