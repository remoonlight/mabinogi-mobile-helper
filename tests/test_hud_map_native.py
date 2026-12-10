from native_geometry import fixture_sha256
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import hud_icons,system_containers,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.nav import map_atlas as maps
from mm_assist.perception import hud_entry_locator as locator
from mm_assist.platform.window import WindowInfo


@pytest.fixture(autouse=True)
def forbid_pixels(monkeypatch):
    monkeypatch.setattr('mm_assist.platform.match.match_template',
        lambda *a, **k: pytest.fail('native controls used pixels'))


@pytest.fixture
def model(monkeypatch):
    sampled_at=time.perf_counter()
    monkeypatch.setattr(time,'perf_counter',lambda:sampled_at)
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/minimap_hidden_20261208.json').read_text('utf-8'))
    data={}
    for row in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    klass=struct.unpack('<Q',read(1,source['game_assembly']+source['framework_rva'],8))[0]
    monkeypatch.setattr(system_containers,'resolve_klass',lambda *a:klass)
    o=_Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10))
    state=NS(source=source,o=o,put=put,geometry_calls=0,disabled=False,changed=False,missing_geometry=False)
    def geometry(*a,**k):
        state.geometry_calls+=1
        if state.missing_geometry:return None
        return {'present':True,'usable':not state.disabled,
                'rect':[1830+(20 if state.changed and state.geometry_calls%2==0 else 0),180,80,48],
                'control':source['minimap']['identity'][-1]}
    monkeypatch.setattr('mm_assist.memory.readers.inventory_ui._graphic_hit',geometry)
    return state


def visible(model):
    _,owner,ui,_,_=model.source['minimap']['identity']
    for obj,key in [(owner,'<IsVisible>k__BackingField'),(owner,'isVisibleByHUDUIVisibleByStep'),(ui,'isVisible')]:
        model.put(model.o.field(obj,key),'<B',1)


def read_model(model):
    return hud_icons.read_hud_map_ui(1,model.source['game_assembly'],model.source['framework_rva'],1920,1440,budget_s=2)


def install_reader(model,monkeypatch,fault=''):
    identity=model.source['before']['process_identity']
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:identity['pid'])
    reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._ga=model.source['game_assembly'];reader._pid=identity['pid']
    monkeypatch.setattr(reader,'_ensure',lambda:True)
    reads=[]
    def stack(**k):
        reads.append(True)
        return ui_stack.UiStackSnap(names=['HudUIStepState']+(['UnknownPopupUIState'] if fault=='covered' else []),
            ready=True,sampled_ts=time.time()-(10 if fault=='stale' else 0),
            process_identity={**identity,'birth':0} if fault=='process' and len(reads)>1 else identity)
    monkeypatch.setattr(reader,'read',stack)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    return reader


def test_current_hidden_minimap_raw_model_does_not_publish_geometry(model):
    native=read_model(model)
    assert native['profile']=='hud_map' and native['identity']==model.source['minimap']['identity']
    assert native['buttons']=={'地圖':{'present':False,'usable':False,'rect':None}}
    assert model.geometry_calls==0
    assert fixture_sha256(ROOT/model.source['original_frame'])==model.source['original_sha256']


@pytest.mark.parametrize('field',['<IsVisible>k__BackingField','isVisibleByHUDUIVisibleByStep','isVisible'])
def test_any_hidden_visibility_flag_suppresses_button(model,field):
    visible(model);_,owner,ui,_,_=model.source['minimap']['identity']
    model.put(model.o.field(ui if field=='isVisible' else owner,field),'<B',0)
    assert not read_model(model)['buttons']['地圖']['present'] and model.geometry_calls==0


@pytest.mark.parametrize('fault',['key','binding','owner','missing_geometry'])
def test_unbound_map_never_publishes_a_button(model,fault):
    visible(model);component,owner,ui,slot,raw=model.source['minimap']['identity'];o=model.o
    if fault=='key':model.put(o.link(raw,'ControlKeySheetId')+0x14,'<H',ord('X'))
    elif fault=='binding':model.put(o.field(owner,'minimapUI'),'<Q',component)
    elif fault=='owner':model.put(o.field(component,'minimapUI'),'<Q',owner)
    else:model.missing_geometry=True
    native=read_model(model)
    assert native is None or not native['buttons']['地圖']['present']


@pytest.mark.parametrize('fault',['','disabled','covered','stale','process','changed'])
def test_formal_map_entry_uses_owned_model_and_declared_geometry_without_pixels(model,monkeypatch,fault):
    visible(model);model.disabled=fault=='disabled';model.changed=fault=='changed'
    install_reader(model,monkeypatch,fault)
    def forbidden(*a,**k):pytest.fail('native map entry requested image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    frame=ClientGeometry((1440,1920))
    where=ui_logic.resolve_navigation(frame,native_only=True,hud_entry='map')
    result=locator.locate_hud_entry({'id':'map'},frame,native_where=where,screen_origin=(300,200))
    assert result['accepted'] is (fault=='')
    assert result['click']==({'client':[1870,204],'norm':[1870/1920,204/1440],'screen':[2170,404]} if not fault else None)


def test_navigation_graph_map_entry_uses_native_reader(model,monkeypatch):
    visible(model);install_reader(model,monkeypatch)
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('graph used image map entry'))
    assert ui_nav._hud_xy(ClientGeometry((1440,1920)),'map',root=None)==(1870,204)


def test_explicit_map_fact_needs_no_image_frame(model,monkeypatch):
    visible(model);install_reader(model,monkeypatch)
    where=ui_logic.resolve_navigation(ClientGeometry((1440,1920)),native_only=True,hud_entry='map')
    assert maps._find_map_open_btn_xy(None,WindowInfo(0,'declared',0,0,1920,1440),native_where=where)==(1870,204)


def test_unbound_map_geometry_does_not_read_live_memory(model,monkeypatch):
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:pytest.fail('old map image read live memory'))
    frame=ClientGeometry((1440,1920));win=WindowInfo(0,'offline',0,0,1920,1440)
    assert maps._find_map_open_btn_xy(frame,win) is None
