from native_geometry import fixture_sha256

from mm_assist.platform import match as _image_match
import copy
import json
import struct
import time
from pathlib import Path

import numpy as np
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import facility_ui
from mm_assist.memory.readers.mmml_ui import select_buttons


def recorded():
    return json.loads((Path(__file__).parent/'fixtures/mmml_controls/parent_return_20261208.json').read_text('utf-8'))


@pytest.fixture
def arena(monkeypatch):
    source=recorded();data={}
    for row in source['checked_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(h,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    names={row['address'] for row in source['checked_fields']
        if bytes.fromhex(row['hex']).split(b'\0')[0]==b'UniqueStringErinn'}
    classes={row['address']-16 for row in source['checked_fields'] if row['size']==8
        and struct.unpack('<Q',bytes.fromhex(row['hex']))[0] in names}
    assert len(classes)==1
    monkeypatch.setattr(facility_ui,'resolve_klass',lambda *a:next(iter(classes)))
    def replay():
        snap=process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3)
        return facility_ui._parent_return(snap,source['game_assembly'],source['parent'],source['child_ui'],False)
    return source,put,replay


def test_current_parent_return_raw_replay_remains_disabled_under_cover(arena):
    source,_,replay=arena
    view=replay()
    assert {k:v for k,v in view.items() if k!='render'}=={k:v for k,v in source['fact'].items() if k!='render'} and source['covered']
    assert {k:v for k,v in view['render'].items() if k not in {'elements','root_control_events'}}=={k:v for k,v in source['fact']['render'].items() if k not in {'elements','root_control_events'}}
    original={row['ptr']:row for row in source['fact']['render']['elements']}
    assert all(row==original[row['ptr']] for row in view['render']['elements'])
    assert view['buttons']['返回']['rect']==[16,16,64,64]
    assert not view['buttons']['返回']['usable']
    assert fixture_sha256(ROOT/source['original_frame'])==source['original_sha256']


def test_declared_enable_change_preserves_actual_geometry(arena):
    source,put,replay=arena
    control=source['fact']['buttons']['返回']['control']
    put(control+parse_int(facility_ui._config()['offsets']['Control.can_execute']),'<BB',1,1)
    view=replay()
    assert view['buttons']['返回']['usable'] and view['buttons']['返回']['rect']==[16,16,64,64]


@pytest.mark.parametrize('fault',['parent_class','service'])
def test_parent_return_rejects_unbound_parent_or_service(arena,fault):
    source,put,replay=arena
    if fault=='service':
        put(source['child_ui']+parse_int(facility_ui._config()['offsets']['Handle.service']),'<Q',0x10000)
        assert replay() is None
    else:
        snap=process.MemorySnapshot(1,deadline=time.perf_counter()+3)
        assert facility_ui._parent_return(snap,source['game_assembly'],source['parent'],source['child_ui'],True) is None


@pytest.mark.parametrize('fault',['off','missing','type','aux'])
def test_root_back_model_controls_enablement(fault):
    render=copy.deepcopy(recorded()['fact']['render'])
    for e in render['elements']:
        if e.get('class')=='MMMLButtonElement':e['can_execute']='0101'
    model=next(a for a in render['root_attributes'] if a['name']=='canGoBack')
    if fault=='off':model['i32']=2
    elif fault=='missing':render['root_attributes'].remove(model)
    elif fault=='type':model['type']=3
    else:model['aux_high']=1
    view=select_buttons(render,root_controls_only=True)
    assert view and not view['buttons']['返回']['usable']


def test_root_back_is_independent_of_item_permissions_and_unrelated_virtual_rows():
    render=copy.deepcopy(recorded()['fact']['render'])
    for e in render['elements']:
        if e.get('class')=='MMMLButtonElement':e['can_execute']='0101'
    render['button_permissions']=[]
    view=select_buttons(render,root_controls_only=True)
    assert set(view['buttons'])=={'返回'} and view['buttons']['返回']['usable']
    scroll=next(e for e in render['elements'] if e['class']=='MMMLScrollElement')
    scroll['virtual']=True
    assert select_buttons(render) is None
    assert select_buttons(render,root_controls_only=True)['buttons']['返回']['usable']


@pytest.mark.parametrize('profile,edge',[(None,'facility_back_craft_hub'),('recipe','facility_back_craft_hub'),
    ('craft','craft_items_back_craft_make'),('craft_recipe','craft_item_recipe_back_craft_items')])
@pytest.mark.parametrize('fault',['','missing','disabled','error','profile','diagnostic'])
def test_return_edges_use_only_explicit_native_data(monkeypatch,profile,edge,fault):
    source=recorded()['fact']
    native={'profile':profile,'facility':'metal','screen_size':source['screen_size'],
            'buttons':{'返回':{'present':True,'usable':True,'rect':[16,16,64,64]}}}
    if fault=='missing':native['buttons']={}
    elif fault=='disabled':native['buttons']['返回']['usable']=False
    elif fault=='error':native['error']='reader_busy'
    elif fault=='profile':native['profile']='hud'
    elif fault=='diagnostic':native['diagnostic_only']=True
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('return used image or close fallback'))
    point=ui_nav.locate_edge({'id':edge},np.zeros((1440,1920,3),np.uint8),memory_view=native)
    assert point==((58,58) if not fault else None)


@pytest.mark.parametrize('profile,node',[('craft','craft_items'),('craft_recipe','craft_item_recipe')])
def test_return_marker_without_native_button_never_uses_old_image(monkeypatch,profile,node):
    monkeypatch.setattr(_image_match, 'match_template', lambda *a, **k: pytest.fail('marker used image return'))
    assert node_inspect.locate_spot(node,'返回',np.zeros((1440,1920,3),np.uint8),
        memory_view={'profile':profile,'buttons':{}}) is None
