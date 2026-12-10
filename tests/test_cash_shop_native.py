import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui,mmml_windows,overlay_ui,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def shop(monkeypatch):
    path=Path(__file__).parent/'fixtures/mmml_controls/cash_shop_current_20261208.json'
    source=json.loads(path.read_text('utf8'));assert source['valid'] and source['same_process'] and source['same_stack']
    assert source['source']==source['source_after']=='dd6fa870f031b44d'
    assert source['stop_before']==source['stop_after'] and source['input_count']==source['screenshots']==0
    return replay(monkeypatch,source)


def replay(monkeypatch,source):
    data={}
    for row in source['checked_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError as exc:
            if size==4096:return None
            raise AssertionError(f'unrecorded field {address:#x}/{size}') from exc
    def put(address,fmt,*values):data.update({address+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    def klass(handle,ga,rva):
        if rva==source['rvas']['UIAPI']:return source['uiapi_class']
        if rva==source['rvas']['PresentationSingleton']:return source['presentation_class']
        assert rva==int(facility_ui._config()['semantic_model']['typeinfo_rva'],0)
        return source['name_table_class']
    monkeypatch.setattr(process,'read_mem',read)
    for module in [overlay_ui,facility_ui,mmml_windows,ui_stack]:monkeypatch.setattr(module,'resolve_klass',klass)
    return NS(source=source,put=put,o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3)))


def read_shop(shop,diagnostics=None,size=(1920,1440)):
    return overlay_ui.read_cash_shop(1,shop.source['ga'],shop.source['rvas']['UIAPI'],*size,
        presentation_rva=shop.source['rvas']['PresentationSingleton'],budget_s=3,diagnostics=diagnostics)


def install(shop,monkeypatch):
    identity=shop.source['before']['process_identity'];reader=ui_stack.Il2CppUiStackReader()
    reader._h=1;reader._pid=identity['pid'];reader._ga=shop.source['ga']
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:copy.deepcopy(identity))
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:identity['pid'])
    monkeypatch.setattr(reader,'read',lambda **kw:ui_stack.UiStackSnap(names=shop.source['before']['names'][:],
        ready=True,sampled_ts=time.time(),process_identity=copy.deepcopy(identity)))
    return reader


def test_actual_cash_shop_close_event_geometry_and_distinct_resource_scopes(shop):
    diagnostics={};fact=read_shop(shop,diagnostics)
    assert fact,diagnostics
    assert fact['profile']=='cash_shop' and fact['src']=='mmml' and fact['present']
    assert fact['buttons']['關閉']==shop.source['selected_view']['buttons']['關閉']
    assert fact['buttons']['關閉']['usable'] and len(fact['identity'])==8
    assert not shop.source['scope_binding']['view_scope_matches_window_scope']
    event=shop.source['selected_view']['render']['root_control_events']['關閉']
    assert event[1]!=shop.source['handle_event_names']['name_0Quit']
    assert ui_nav.locate_edge({'id':'cash_shop_close_main_hud'},None,memory_view=fact,client_size=(1920,1440))==(1862,58)


@pytest.mark.parametrize('fault',['created','state','player','vm_handle','scope','back_disabled','disabled','execute','layout','snapshot'])
def test_changed_shop_ownership_layout_or_permissions_never_authorize_close(shop,monkeypatch,fault):
    o=shop.o;put=shop.put;b=shop.source['binding'];hit=shop.source['selected_view']['buttons']['關閉']
    offsets={k:int(v,0) if isinstance(v,str) else v for k,v in facility_ui._config()['offsets'].items()}
    if fault=='created':put(o.field(b['instance'],'isCreated'),'<B',0)
    elif fault=='state':put(_inherited_field(o,b['instance'],'<UIState>k__BackingField'),'<Q',b['instance'])
    elif fault=='player':put(b['player']+0x28,'<Q',b['vm'])
    elif fault=='vm_handle':put(o.field(b['vm'],'handle'),'<Q',b['instance'])
    elif fault=='scope':put(b['view_scope']+offsets['Scope.destroyed'],'<B',1)
    elif fault=='back_disabled':put(o.field(b['ui'],'shouldDisableBackButton'),'<B',1)
    elif fault=='disabled':put(hit['control']+offsets['Control.enabled'],'<B',0)
    elif fault=='execute':put(hit['control']+offsets['Control.can_execute'],'<BB',1,0)
    elif fault=='layout':put(hit['element']+offsets['Element.dirty'],'<B',1)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    fact=read_shop(shop)
    assert not fact or not fact['buttons']['關閉']['usable']
    if fact:assert ui_nav.locate_edge({'id':'cash_shop_close_main_hud'},None,memory_view=fact,client_size=(1920,1440)) is None


def test_formal_navigation_and_status_publisher_use_actual_shop_mmml(shop,monkeypatch):
    reader=install(shop,monkeypatch)
    try:
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('cash shop reached image matching'))
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='cash_shop' and where.mmml_view['profile']=='cash_shop'
        assert ui_nav.locate_edge({'id':'cash_shop_close_main_hud'},None,
            memory_view=where.mmml_view,client_size=(1920,1440))==(1862,58)
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader
        monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view==where.mmml_view
    finally:reader._h=None


def test_pending_shop_has_no_image_fallback_in_page_or_close_detection(shop,monkeypatch):
    reader=install(shop,monkeypatch)
    try:
        monkeypatch.setattr(reader,'read_cash_shop_ui',lambda *a,**kw:None)
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('pending shop requested a template'))
        where=ui_logic.resolve_navigation(np.zeros((1440,1920,3),np.uint8),reader=reader)
        assert where.node=='unknown' and where.mmml_view is None
        assert ui_nav.locate_edge({'id':'cash_shop_close_main_hud'},np.zeros((1440,1920,3),np.uint8)) is None
    finally:reader._h=None


@pytest.mark.parametrize('fault',['identity','owner','profile','source','present','error','diagnostic'])
def test_invalid_explicit_cash_fact_never_reaches_image_fallback(shop,monkeypatch,fault):
    fact=read_shop(shop)
    if fault=='identity':fact['identity']=[]
    elif fault in {'owner','profile','source'}:fact[{'owner':'owner_kind','profile':'profile','source':'src'}[fault]]='other'
    elif fault=='present':fact['present']=False
    elif fault=='error':fact['error']='changed'
    else:fact['diagnostic_only']=True
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('invalid cash fact reached template'))
    assert ui_nav.locate_edge({'id':'cash_shop_close_main_hud'},None,memory_view=fact,client_size=(1920,1440)) is None


def test_unknown_popup_cannot_be_covered_by_cash_shop_recognition(shop,monkeypatch):
    original=ui_stack._read_current_state_stacks
    def covered(*args,**kwargs):
        stacks,names,category,states=original(*args,**kwargs)
        return stacks,names+['UnknownPopupUIState'],category,states
    monkeypatch.setattr(ui_stack,'_read_current_state_stacks',covered)
    assert read_shop(shop) is None


def test_common_popup_keeps_priority_over_cash_shop_in_both_publishers(shop,monkeypatch):
    reader=install(shop,monkeypatch)
    try:
        shop.source['before']['names'].append('ButtonCommonPopupInstance')
        path=Path(__file__).parent/'fixtures/prefab_controls/network_retry_20261206.json'
        fact=json.loads(path.read_text('utf8'))['fact']
        fact['process_identity']=shop.source['before']['process_identity']
        monkeypatch.setattr(reader,'read_popup_ui',lambda *a,**kw:copy.deepcopy(fact))
        monkeypatch.setattr(reader,'read_cash_shop_ui',lambda *a,**kw:pytest.fail('cash shop hid common popup'))
        assert ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440)).node=='network_retry'
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader
        monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view['profile']=='network_retry'
    finally:reader._h=None


def test_shared_cash_api_discards_a_changed_process_binding(shop,monkeypatch):
    reader=install(shop,monkeypatch);reads=[]
    def identity(*a):
        value=copy.deepcopy(shop.source['before']['process_identity']);reads.append(1)
        if len(reads)>1:value['birth']+=1
        return value
    monkeypatch.setattr(ui_stack,'read_identity',identity)
    try:
        diagnostic={}
        assert reader.read_cash_shop_ui(1920,1440,diagnostics=diagnostic) is None
        assert diagnostic['error']=='process_binding_changed'
    finally:reader._h=None
