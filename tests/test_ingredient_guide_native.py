import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui, ingredient_guide_ui as guide, mmml_windows, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo

SOURCE = Path(__file__).parent/'fixtures/mmml_controls/ingredient_guide_current_20261208.json'
EDGE = {'id':'ingredient_guide_cancel_item_info','from':'ingredient_guide','to':'item_info'}


@pytest.fixture
def model(monkeypatch):
    source = json.loads(SOURCE.read_text('utf8'))
    data = {r['address']+i:b for r in source['checked_fields'] for i,b in enumerate(bytes.fromhex(r['hex']))}
    def read(handle, address, size):
        try:
            return bytes(data[a] for a in range(address,address+size))
        except KeyError:
            return None
    def put(address, fmt, *values):
        data.update({address+i:b for i,b in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(guide,'resolve_klass',lambda *a:source['uiapi_class'])
    monkeypatch.setattr(facility_ui,'resolve_klass',lambda *a:source['name_table_class'])
    monkeypatch.setattr(mmml_windows,'resolve_klass',lambda h,ga,rva:
                        source['uiapi_class'] if rva==source['rvas']['UIAPI'] else source['name_table_class'])
    o = _Objects(process.MemorySnapshot(1,reader=read,deadline=float('inf')))
    ids = source['view']['identity']
    return NS(source=source,read=read,put=put,o=o,instance=ids[1],state=ids[2],component=ids[3],ui=ids[4])


def read_model(m, size=(1920,1440), diagnostics=None):
    return guide.read_ingredient_guide(1,m.source['ga'],m.source['rvas']['UIAPI'],*size,
                                     budget_s=3,diagnostics=diagnostics)


def install_reader(m, monkeypatch):
    identity = m.source['before']['process_identity']
    reader = ui_stack.Il2CppUiStackReader()
    reader._h,reader._pid,reader._ga = 1,identity['pid'],identity['module_base']
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:copy.deepcopy(identity))
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:identity['pid'])
    monkeypatch.setattr(reader,'read',lambda **k:ui_stack.UiStackSnap(
        names=m.source['before']['names'][:],ready=True,sampled_ts=time.time(),
        process_identity=copy.deepcopy(identity)))
    return reader


def test_captured_missing_tool_uses_its_cancel_not_the_fullscreen_shield(model, monkeypatch):
    assert model.source['snapshot_valid']
    fact = read_model(model)
    assert fact['profile']=='ingredient_guide' and fact['present']
    assert fact['buttons']['取消']['rect']==pytest.approx([521.9999389648438,1046,556,80])
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('native cancel requested a template'))
    assert ui_nav.locate_edge(EDGE,None,memory_view=fact,client_size=(1920,1440))==(960,1303)
    assert [e['id'] for e in ui_nav.path_edges('ingredient_guide','main_hud')]==[
        EDGE['id'],'item_info_back_inventory','inventory_close_main_hud']


@pytest.mark.parametrize('fault',['player','state_type','component_type','guides','quest','handle'])
def test_unbound_or_other_guide_never_supplies_cancel(model,fault):
    m=model
    if fault=='player':m.put(_inherited_field(m.o,m.instance,'player'),'<Q',0)
    elif fault=='state_type':m.put(m.o.field(m.state,'Type'),'<i',1)
    elif fault=='component_type':m.put(m.o.field(m.component,'Type'),'<i',1)
    elif fault=='guides':m.put(m.o.field(m.state,'IngredientGuides'),'<Q',0)
    elif fault=='quest':m.put(m.o.field(m.state,'QuestStaticDataId'),'<q',0)
    else:m.put(_inherited_field(m.o,m.instance,'<uiHandle>k__BackingField'),'<Q',0)
    assert read_model(m) is None


@pytest.mark.parametrize('size',[(0,1440),(True,1440),(1920,1080)])
def test_invalid_client_cannot_get_cancel(model,size):
    assert read_model(model,size) is None


def test_disabled_back_button_is_not_clicked(model):
    model.put(model.o.field(model.ui,'shouldDisableBackButton'),'<B',1)
    fact=read_model(model)
    assert not fact['buttons']['取消']['usable']
    assert ui_nav.locate_edge(EDGE,None,memory_view=fact,client_size=(1920,1440)) is None


def test_unknown_visibility_cannot_get_cancel(model,monkeypatch):
    monkeypatch.setattr(guide,'read_mmml_windows',lambda *a,**k:None)
    assert read_model(model) is None


def test_hidden_window_keeps_cancel_unusable(model,monkeypatch):
    fact=read_model(model)
    monkeypatch.setattr(guide,'read_mmml_windows',lambda *a,**k:{'windows':[
        {'window':fact['window'],'root_tag':'IngredientGuideUI','visible':False}]})
    hidden=read_model(model)
    assert not hidden['present'] and not hidden['buttons']['取消']['usable']


def test_snapshot_change_cannot_publish_an_old_cancel(model,monkeypatch):
    target=model.o.field(model.state,'Type');seen=[0]
    def read(handle,address,size):
        raw=model.read(handle,address,size)
        if raw is not None and address<=target and target+4<=address+size:
            seen[0]+=1
            if seen[0]>1:
                changed=bytearray(raw)
                struct.pack_into('<i',changed,target-address,1)
                return bytes(changed)
        return raw
    monkeypatch.setattr(process,'read_mem',read)
    d={}
    assert read_model(model,diagnostics=d) is None
    assert 'changed:' in d['error']


def test_covered_instance_cannot_supply_cancel(model,monkeypatch):
    original=guide._ui_instances
    def covered(*args,**kwargs):
        stacking,instances=original(*args,**kwargs)
        return stacking,{**instances,'UnknownPopupUIInstance':123456}
    monkeypatch.setattr(guide,'_ui_instances',covered)
    assert read_model(model) is None


def test_formal_resolver_and_status_observer_publish_guide_before_parent_card(model,monkeypatch):
    reader=install_reader(model,monkeypatch)
    try:
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='ingredient_guide' and where.known
        assert where.mmml_view['profile']=='ingredient_guide'
        from mm_assist.life_execute.ui_act import _from_node
        assert _from_node(where)=='ingredient_guide'
        monitor=SceneMonitor(load_config())
        monitor._stack_reader,monitor._last_win=reader,WindowInfo(0,'fixture',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view['profile']=='ingredient_guide'
    finally:
        reader._h=None


def test_pending_guide_cannot_fall_back_to_parent_or_pixels(model,monkeypatch):
    reader=install_reader(model,monkeypatch)
    monkeypatch.setattr(reader,'read_ingredient_guide_ui',lambda *a,**k:None)
    monkeypatch.setattr(reader,'read_item_card_ui',lambda *a,**k:pytest.fail('guide fell through to parent'))
    try:
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='unknown' and where.mmml_view is None
    finally:
        reader._h=None


@pytest.mark.parametrize('fault',['identity','owner','source','present','error','diagnostic'])
def test_invalid_fact_cannot_locate_cancel(model,fault):
    fact=read_model(model)
    if fault=='identity':fact['identity']=[]
    elif fault=='owner':fact['owner_kind']='other'
    elif fault=='source':fact['src']='other'
    elif fault=='present':fact['present']=False
    elif fault=='error':fact['error']='changed'
    else:fact['diagnostic_only']=True
    assert ui_nav.locate_edge(EDGE,None,memory_view=fact,client_size=(1920,1440)) is None


@pytest.mark.parametrize('accepted',[True,False])
def test_public_navigation_cancels_once_and_waits_for_independent_parent(model,monkeypatch,accepted):
    import mm_assist.life_execute.ui_act as act
    frame=np.zeros((1440,1920,3),dtype=np.uint8)
    shown=[True];clicks=[]
    fact=read_model(model)
    def resolve(_):
        return ui_logic.UiWhere('ingredient_guide' if shown[0] else 'item_info:白霜金龜子',
            0,0,None,'direct+mem',stack_ready=True,stack_sampled_ts=time.time(),
            stack_names=tuple(model.source['before']['names']) if shown[0] else ('DetailCardUIInstance',),
            mmml_view=fact if shown[0] else {'profile':'item_card'})
    def click(x,y):
        clicks.append((x,y))
        if accepted:shown[0]=False
        return accepted
    monkeypatch.setattr(ui_nav,'_verify_late_edges',lambda *a,**k:None)
    monkeypatch.setattr(act,'pump_aborted',lambda:False)
    result=ui_nav.ensure_node('item_info',grab=lambda:frame,click=click,resolve=resolve,
        native_only=True,sleep_fn=lambda _:None)
    assert result.ok is accepted
    assert clicks==[(960,1303)]
    assert shown[0] is not accepted
