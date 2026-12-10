import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import inventory_ui, map_ui, ui_stack
from test_inventory_ui_memory import SyntheticInventoryMemory

EDGE = {'id': 'map_dunbarton_x_main_hud', 'from': 'map_dunbarton', 'to': 'main_hud'}
LAYOUT = Path(__file__).parent/'fixtures/prefab_controls/map_close_layout_20261208.json'


@pytest.fixture
def model(monkeypatch):
    evidence = json.loads(LAYOUT.read_text(encoding='utf-8'))
    schemas = {r['typeinfo_name'].rsplit('.', 1)[-1].removesuffix('_TypeInfo'):r['fields'] for r in evidence['types']}
    m = SyntheticInventoryMemory()
    def obj(kind, **values):
        if kind not in schemas:
            return m.obj(kind, values)
        fields = schemas[kind]
        klass, table = m.alloc(), m.alloc(8192)
        m.put(klass+0x10, '<Q', m.cstr(kind))
        m.put(klass+0x120, '<H', len(fields))
        m.put(klass+0x80, '<Q', table)
        for i, (key, offset) in enumerate(fields.items()):
            m.put(table+i*32, '<QQQiI', m.cstr(key), 0, klass, offset, 0)
        pointer = m.alloc()
        m.put(pointer, '<Q', klass)
        refs = {key:pointer+offset for key,offset in fields.items()}
        for key,value in values.items():
            m.put(refs[key], '<B' if type(value) is bool else '<Q', value)
        return pointer,refs
    off = {k:parse_int(v) for k,v in ui_stack._cfg()['offsets'].items()}
    geo = inventory_ui.load_config()['offsets']
    native = m.alloc()
    m.put(native+geo['NativeBehaviour.active'], '<B', 1)
    rect,_ = obj('RectTransform')
    canvas,_ = obj('Canvas')
    graphic,_ = obj('NonDrawingGraphic')
    m.put(graphic+0x10, '<Q', native)
    m.put(graphic+geo['Graphic.m_RaycastTarget'], '<B', 1)
    m.put(graphic+geo['Graphic.m_RectTransform'], '<Q', rect)
    m.put(graphic+geo['Graphic.m_Canvas'], '<Q', canvas)
    raw,raw_fields = obj('ButtonSlot', RaycastTarget=graphic, currentState=1)
    wrapper,_ = obj('UISlot`1')
    m.put(wrapper+0x28, '<Q', raw)
    ray,_ = obj('UISlot`1')
    m.put(ray+0x28, '<Q', graphic)
    control,control_fields = obj('ButtonControl', uiSlot=wrapper, enabled=1, interactable=1,
        canExecuteNullable=0, **{'<RaycastTarget>k__BackingField':ray})
    slot,slot_fields = obj('MapButtonUISlot', **{'<CloseButton>k__BackingField':wrapper})
    ui,ui_fields = obj('MapButtonUI', UISlot=slot, closeButton=control, isVisible=True)
    resource,_ = obj('UIResourceScope')
    scope,_ = obj('MapResourceScope')
    m.put(scope+off['MapResourceScope.ResourceScope'], '<Q', resource)
    instance,instance_fields = obj('MapUIInstance', mapButtonUI=ui, mapShowHideResourceScope=scope,
        isComponentCreated=True, isRegisteredAsStackingListener=True)
    stacking,_ = obj('UIStackingService')
    api,static = m.alloc(), m.alloc()
    m.put(api+off['Il2CppClass.static_fields'], '<Q', static)
    m.put(static+off['UIAPI.static.Stacking'], '<Q', stacking)
    state = NS(m=m,off=off,geo=geo,evidence=evidence,api=api,static=static,stacking=stacking,
        identity=(instance,scope,resource),instance_fields=instance_fields,ui_fields=ui_fields,
        slot_fields=slot_fields,control_fields=control_fields,raw_fields=raw_fields,graphic=graphic,
        native=native,wrapper=wrapper,raw=raw,control=control,scope=scope,resource=resource,
        geometry_calls=0,geometry_missing=False,geometry_changed=False)
    def geometry(*a, **kw):
        state.geometry_calls += 1
        if state.geometry_missing:
            return None
        return [1856+(20 if state.geometry_changed and state.geometry_calls%2 == 0 else 0),20,40,40]
    monkeypatch.setattr(process, 'read_mem', m.read)
    monkeypatch.setattr(map_ui, 'resolve_klass', lambda *a:api)
    monkeypatch.setattr(inventory_ui, 'overlay_rect', geometry)
    return state


def read_model(m, width=1920, height=1440):
    return map_ui.read_map_controls(1,1,1,width,height,stacking=m.stacking,
        map_identity=m.identity,offsets=m.off,budget_s=2)


def install_reader(m, monkeypatch, fault=''):
    identity = {**m.evidence['process_identity'], 'pid':1234, 'birth':'declared-map-close'}
    reader = ui_stack.Il2CppUiStackReader()
    reader._h,reader._ga,reader._pid = 1,1,1234
    monkeypatch.setattr(ui_stack, 'read_identity', lambda *a:identity)
    monkeypatch.setattr(ui_stack, 'find_game_pid', lambda:1234)
    monkeypatch.setattr(reader, '_names_from_players', lambda:([],m.stacking))
    monkeypatch.setattr(reader, '_active_map_listener', lambda *a:m.identity)
    calls = []
    def read(**kw):
        calls.append(1)
        return ui_stack.UiStackSnap(names=['MapUIInstance']+(['UnknownPopup'] if fault=='covered' else []),
            ready=True, sampled_ts=time.time()-(10 if fault=='stale' else 0),
            map_identity=m.identity, map_view={'map_type':2,'resource_name':'Dunbarton','titles':{'town':'杜巴頓'}},
            process_identity={**identity,'birth':'different'} if fault=='process' and len(calls)>1 else identity)
    monkeypatch.setattr(reader, 'read', read)
    return reader


def test_actual_layout_is_separate_from_declared_objects_and_geometry(model):
    m = model
    assert m.evidence['kind']=='current_runtime_layout_only'
    assert m.evidence['button_geometry_captured'] is False
    slot = next(r for r in m.evidence['types'] if r['typeinfo_name'].endswith('.MapButtonUISlot_TypeInfo'))
    assert slot['fields']['<CloseButton>k__BackingField']==0x88
    fact = read_model(m)
    assert fact['profile']=='map_controls' and fact['map_identity']==list(m.identity)
    assert fact['buttons']['關閉']['usable'] and fact['buttons']['關閉']['rect']==[1856,20,40,40]
    assert m.geometry_calls==1


@pytest.mark.parametrize('fault',['hidden','inactive','raycast','disabled','interactable','can_execute',
    'registration','component','destroyed','scope_binding','slot_binding','root_binding','wrong_type','missing_geometry'])
def test_close_needs_current_visible_enabled_owned_control(model, fault):
    m = model
    if fault=='hidden':m.m.put(m.ui_fields['isVisible'], '<B', 0)
    if fault=='inactive':m.m.put(m.native+m.geo['NativeBehaviour.active'], '<B', 0)
    if fault=='raycast':m.m.put(m.graphic+m.geo['Graphic.m_RaycastTarget'], '<B', 0)
    if fault in ('disabled','interactable'):
        m.m.put(m.control_fields['enabled' if fault=='disabled' else 'interactable'], '<B', 0)
    if fault=='can_execute':m.m.put(m.control_fields['canExecuteNullable'], '<BB', 1, 0)
    if fault in ('registration','component'):
        m.m.put(m.instance_fields['isRegisteredAsStackingListener' if fault=='registration' else 'isComponentCreated'], '<B', 0)
    if fault=='destroyed':m.m.put(m.resource+m.off['UIResourceScope.isDestroyed'], '<B', 1)
    if fault=='scope_binding':m.m.put(m.instance_fields['mapShowHideResourceScope'], '<Q', m.resource)
    if fault=='slot_binding':m.m.put(m.control_fields['uiSlot'], '<Q', m.raw)
    if fault=='root_binding':m.m.put(m.static+m.off['UIAPI.static.Stacking'], '<Q', m.resource)
    if fault=='wrong_type':m.m.put(m.wrapper+0x28, '<Q', m.control)
    if fault=='missing_geometry':m.geometry_missing=True
    fact = read_model(m)
    assert fact is None or not fact['buttons']['關閉']['usable']
    if fault=='hidden':assert m.geometry_calls==0


@pytest.mark.parametrize('size',[(0,1440),(True,1440),(1920,16385),(1920,float('nan'))])
def test_invalid_client_size_never_reads_geometry(model,size):
    assert read_model(model,*size) is None and model.geometry_calls==0


def test_button_rebinding_invalidates_the_whole_snapshot(model,monkeypatch):
    m = model
    def mutate(*a,**kw):
        m.m.put(m.wrapper+0x28, '<Q', m.control)
        return [1856,20,40,40]
    monkeypatch.setattr(inventory_ui, 'overlay_rect', mutate)
    assert read_model(m) is None


@pytest.mark.parametrize('fault',['','disabled','covered','stale','process','geometry_changed'])
def test_formal_navigation_consumes_paired_map_buttons(model,monkeypatch,fault):
    m = model
    if fault=='disabled':m.m.put(m.control_fields['enabled'], '<B', 0)
    m.geometry_changed=fault=='geometry_changed'
    reader = install_reader(m,monkeypatch,fault)
    monkeypatch.setattr(ui_nav, '_match', lambda *a,**kw:pytest.fail('native close used image matching'))
    where = ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
    point = ui_nav.locate_edge(EDGE,None,memory_view=where.mmml_view,native_only=True,client_size=(1920,1440))
    assert point==((1876,40) if not fault else None)


@pytest.mark.parametrize('native_only',[True,False])
def test_explicit_map_fact_precedes_images(model,monkeypatch,native_only):
    fact = read_model(model)
    monkeypatch.setattr(ui_nav, '_match', lambda *a,**kw:pytest.fail('explicit native map fact used image'))
    assert ui_nav.locate_edge(EDGE,None,memory_view=fact,native_only=native_only,client_size=(1280,960))==(1251,27)


@pytest.mark.parametrize('fault',['profile','source','identity','owner','error','diagnostic'])
def test_explicit_native_map_fact_cannot_use_other_page_or_owner(model,fault):
    fact = read_model(model)
    if fault=='profile':fact['profile']='hud'
    if fault=='source':fact['src']='diagnostic'
    if fault=='identity':fact['identity']=None
    if fault=='owner':fact['map_identity']=[1,2,3]
    if fault=='error':fact['error']='changed'
    if fault=='diagnostic':fact['diagnostic_only']=True
    assert ui_nav.locate_edge(EDGE,None,memory_view=fact,native_only=True,client_size=(1920,1440)) is None


def test_map_listener_change_refuses_published_fact(model,monkeypatch):
    m = model
    reader = install_reader(m,monkeypatch)
    calls = []
    def listener(*a):
        calls.append(1)
        return m.identity if len(calls)==1 else (m.identity[0]+8,*m.identity[1:])
    monkeypatch.setattr(reader, '_active_map_listener', listener)
    diagnostic = {}
    assert reader.read_map_ui(1920,1440,diagnostics=diagnostic) is None
    assert diagnostic['error']=='map_listener_changed'


