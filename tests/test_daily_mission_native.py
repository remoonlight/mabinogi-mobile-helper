import json
from pathlib import Path

import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers import facility_ui,overlay_ui
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo
from test_cash_shop_native import install,replay


@pytest.fixture
def daily(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/daily_mission_20261210.json').read_bytes())
    assert source['valid'] and source['same_process'] and source['same_stack']
    assert source['source']==source['source_after'] and source['stop_before']==source['stop_after']
    assert source['input_count']==source['screenshots']==0
    return replay(monkeypatch,source)


def observe(daily,size=(1920,1440)):
    s=daily.source
    return overlay_ui.read_overlay(1,s['ga'],s['rvas']['UIAPI'],*size,
        presentation_rva=s['rvas']['PresentationSingleton'],budget_s=3)


@pytest.mark.parametrize('size,point',[((1920,1440),(1862,58)),((1280,960),(1242,38))])
def test_daily_close_uses_its_captured_event_and_geometry(daily,monkeypatch,size,point):
    fact=observe(daily,size)
    assert fact['owner_kind']=='daily_mission' and fact['present']
    assert fact['buttons']['關閉']==daily.source['fact']['buttons']['關閉']
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('image matching'))
    assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},None,memory_view=fact,client_size=size)==point


@pytest.mark.parametrize('fault',['component_vm','instance_vm','controller_component','controller_state',
    'controller_handle','need_init','scope','template','controller_type'])
def test_daily_controller_model_and_resource_must_belong_to_current_page(daily,fault):
    m=daily;o=m.o;_,instance,state,component,ui,vm,player=m.source['fact']['identity']
    controller=o.link(instance,'controller')
    if fault=='component_vm':m.put(o.field(component,'_viewModel'),'<Q',component)
    elif fault=='instance_vm':m.put(o.field(instance,'viewModel'),'<Q',component)
    elif fault=='controller_component':m.put(o.field(controller,'viewModelComponent'),'<Q',controller)
    elif fault=='controller_state':m.put(o.field(controller,'uiState'),'<Q',instance)
    elif fault=='controller_handle':m.put(_inherited_field(o,controller,'handle'),'<Q',vm)
    elif fault=='need_init':m.put(o.field(component,'<IsNeedInit>k__BackingField'),'<B',1)
    elif fault=='scope':m.put(o.link(component,'resourceScope')+int(facility_ui._config()['offsets']['Scope.destroyed'],0),'<B',1)
    elif fault=='template':m.put(o.ptr(_inherited_field(o,instance,'strTemplateName'))+0x14,'<H',ord('X'))
    else:m.put(o.field(instance,'controller'),'<Q',component)
    assert observe(m) is None


def test_daily_close_reaches_formal_navigation_inspection_and_status(daily,monkeypatch):
    reader=install(daily,monkeypatch)
    try:
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('image matching'))
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='overlay' and where.mmml_view['owner_kind']=='daily_mission'
        assert node_inspect.locate_spot('overlay','关闭/X',None,memory_view=where.mmml_view,client_size=(1920,1440))==(1862,58)
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader
        monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view==where.mmml_view
    finally:reader._h=None


def test_daily_state_without_owned_native_fact_is_pending(daily):
    from types import SimpleNamespace
    names=daily.source['before']['names']
    view=SimpleNamespace(raw={'ui_stack_names':names,'ui_stack_ready':True},mmml_view=None)
    assert node_inspect._popup_node_from_view(view)==''
    assert node_inspect._native_shell_pending(names,'overlay',False,False)
