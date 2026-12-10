import copy
import json
import time
from pathlib import Path

import numpy as np
import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui,overlay_ui,ui_stack
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo
from test_cash_shop_native import install,replay


@pytest.fixture
def wallet(monkeypatch):
    path=Path(__file__).parent/'fixtures/mmml_controls/currency_wallet_current_20261208.json'
    source=json.loads(path.read_text('utf8'))
    assert source['valid'] and source['same_process'] and source['same_stack'] and source['window_unchanged']
    assert source['source']==source['source_after']=='a08af652999ee306'
    assert source['stop_before']==source['stop_after'] and source['input_count']==source['screenshots']==0
    return replay(monkeypatch,source)


def read_wallet(wallet,**kwargs):
    return overlay_ui.read_currency_wallet(1,wallet.source['ga'],wallet.source['rvas']['UIAPI'],1920,1440,
        presentation_rva=wallet.source['rvas']['PresentationSingleton'],budget_s=3,**kwargs)


def test_recorded_wallet_close_uses_current_model_and_geometry(wallet):
    diagnostic={};fact=read_wallet(wallet,diagnostics=diagnostic)
    assert fact,diagnostic
    assert fact['profile']==fact['owner_kind']=='currency_wallet' and fact['present']
    assert fact['buttons']['關閉']==wallet.source['selected_view']['buttons']['關閉']
    assert ui_nav.locate_edge({'id':'currency_wallet_close_main_hud'},None,
        memory_view=fact,client_size=(1920,1440))==(1862,58)
    assert node_inspect.locate_spot('currency_wallet','右上 X',None,
        memory_view=fact,client_size=(1920,1440))==(1862,58)
    assert [e['id'] for e in ui_nav.path_edges('currency_wallet','main_hud')]==['currency_wallet_close_main_hud']
    assert ui_nav.path_edges('currency_wallet','craft_hub')[0]['id']=='currency_wallet_close_main_hud'


@pytest.mark.parametrize('fault',['state','player','vm_handle','controller_component','controller_state',
    'back_disabled','disabled','execute','layout','snapshot'])
def test_wallet_binding_or_permission_changes_reject_close(wallet,monkeypatch,fault):
    o=wallet.o;put=wallet.put;b=wallet.source['binding'];hit=wallet.source['selected_view']['buttons']['關閉']
    offsets={k:int(v,0) if isinstance(v,str) else v for k,v in facility_ui._config()['offsets'].items()}
    if fault=='state':put(_inherited_field(o,b['instance'],'<UIState>k__BackingField'),'<Q',b['instance'])
    elif fault=='player':put(b['player']+0x28,'<Q',b['vm'])
    elif fault=='vm_handle':put(o.field(b['vm'],'handle'),'<Q',b['instance'])
    elif fault=='controller_component':put(o.field(b['controller'],'viewModelComponent'),'<Q',b['vm'])
    elif fault=='controller_state':put(o.field(b['controller'],'uiState'),'<Q',b['instance'])
    elif fault=='back_disabled':put(o.field(b['ui'],'shouldDisableBackButton'),'<B',1)
    elif fault=='disabled':put(hit['control']+offsets['Control.enabled'],'<B',0)
    elif fault=='execute':put(hit['control']+offsets['Control.can_execute'],'<BB',1,0)
    elif fault=='layout':put(hit['element']+offsets['Element.dirty'],'<B',1)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    fact=read_wallet(wallet)
    assert not fact or not fact['buttons']['關閉']['usable']
    assert ui_nav.locate_edge({'id':'currency_wallet_close_main_hud'},None,
        memory_view=fact,client_size=(1920,1440)) is None


def test_wallet_navigation_and_status_publish_paired_native_fact(wallet,monkeypatch):
    reader=install(wallet,monkeypatch)
    try:
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('wallet reached image matching'))
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='currency_wallet' and where.source=='direct+mem'
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader
        monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view==where.mmml_view
    finally:reader._h=None


@pytest.mark.parametrize('native_only',[False,True])
def test_pending_wallet_never_uses_image_or_parent_page(wallet,monkeypatch,native_only):
    reader=install(wallet,monkeypatch)
    try:
        monkeypatch.setattr(reader,'read_currency_wallet_ui',lambda *a,**kw:None)
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('pending wallet requested image'))
        where=ui_logic.resolve_navigation(np.zeros((1440,1920,3),np.uint8),reader=reader,native_only=native_only)
        assert where.node=='unknown' and where.mmml_view is None
        assert ui_nav.locate_edge({'id':'currency_wallet_close_main_hud'},None,client_size=(1920,1440)) is None
    finally:reader._h=None


@pytest.mark.parametrize('fault',['identity','owner','profile','source','present','error','diagnostic'])
def test_invalid_wallet_fact_never_authorizes_native_close(wallet,monkeypatch,fault):
    fact=read_wallet(wallet)
    if fault=='identity':fact['identity']=[]
    elif fault in {'owner','profile','source'}:fact[{'owner':'owner_kind','profile':'profile','source':'src'}[fault]]='other'
    elif fault=='present':fact['present']=False
    elif fault=='error':fact['error']='changed'
    else:fact['diagnostic_only']=True
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('invalid wallet fact requested image'))
    assert ui_nav.locate_edge({'id':'currency_wallet_close_main_hud'},None,memory_view=fact,client_size=(1920,1440)) is None
    assert node_inspect.locate_spot('currency_wallet','右上 X',None,memory_view=fact,client_size=(1920,1440)) is None


def test_wallet_reader_rejects_new_covering_layer(wallet,monkeypatch):
    original=ui_stack._read_current_state_stacks
    def covered(*args,**kwargs):
        stacks,names,category,states=original(*args,**kwargs)
        return stacks,names+['UnknownPopupUIState'],category,states
    monkeypatch.setattr(ui_stack,'_read_current_state_stacks',covered)
    assert read_wallet(wallet) is None


def test_wallet_api_discards_changed_process_binding(wallet,monkeypatch):
    reader=install(wallet,monkeypatch);reads=[]
    def identity(*args):
        result=copy.deepcopy(wallet.source['before']['process_identity']);reads.append(1)
        if len(reads)>1:result['birth']+=1
        return result
    monkeypatch.setattr(ui_stack,'read_identity',identity)
    try:
        diagnostic={}
        assert reader.read_currency_wallet_ui(1920,1440,diagnostics=diagnostic) is None
        assert diagnostic['error']=='process_binding_changed'
    finally:reader._h=None
