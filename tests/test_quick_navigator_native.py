import copy
import json
from pathlib import Path
import struct
from types import SimpleNamespace as NS

import numpy as np

import pytest

from mm_assist.config import AppConfig,load_config
from mm_assist.life_execute import repair_dialog,ui_logic,ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers import overlay_ui,facility_ui,mmml_ui,ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.perception.scene import SceneMonitor
from mm_assist.perception.process_sense import _memory_facility_button
from mm_assist.platform.window import WindowInfo
from synthetic_hud_facts import install_hud
from test_cash_shop_native import install,replay


@pytest.fixture
def menu(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/quick_navigator_current_20261208.json').read_text('utf8'))
    assert source['valid'] and source['same_process'] and source['same_stack'] and source['window_unchanged']
    assert source['source']==source['source_after']=='edf71d061a432114'
    assert source['stop_before']==source['stop_after'] and source['input_count']==source['screenshots']==0
    return replay(monkeypatch,source)


def read_menu(menu,diagnostics=None):
    return overlay_ui.read_quick_navigator(1,menu.source['ga'],menu.source['rvas']['UIAPI'],1920,1440,
        presentation_rva=menu.source['rvas']['PresentationSingleton'],budget_s=3,diagnostics=diagnostics)


def test_current_menu_closes_with_owned_masks_outside_current_content(menu):
    diagnostic={};fact=read_menu(menu,diagnostic)
    assert fact,diagnostic
    assert fact['profile']==fact['owner_kind']=='quick_navigator' and fact['present']
    hit=fact['buttons']['關閉'];assert hit['usable'] and len(hit['mask_controls'])==2
    assert hit['content_bounds']==pytest.approx([0,190,1599.9994506835938,1010])
    point=_memory_facility_button(None,fact,'關閉','',client_size=(1920,1440))
    assert point['ok'] and point['click_client']==[960,114]
    assert point['bbox']['y']+point['bbox']['h']<=round(hit['content_bounds'][1]*1.2)


@pytest.mark.parametrize('fault',['inactive','created','loading','dropdown','photo'])
def test_menu_transition_and_photo_modes_do_not_publish_outside_point(menu,fault):
    component=menu.source['binding']['controller'];o=menu.o
    keys={'inactive':'<IsUIActive>k__BackingField','created':'isJustCreated',
        'loading':'<IsStageObjectLoading>k__BackingField','dropdown':'<IsToggleGroupDropdownOpen>k__BackingField'}
    if fault in keys:menu.put(o.field(component,keys[fault]),'<B',int(fault!='inactive'))
    else:
        row=next(a for a in menu.source['root_attributes'] if a['name']=='isPhotomode')
        needle=struct.pack('<iBBHi',row['name_id'],row['type'],row['aux_high'],row['aux_low'],row['i32'])
        addresses={field['address']+i for field in menu.source['checked_fields']
            for raw in [bytes.fromhex(field['hex'])] for i in range(len(raw)-11) if raw[i:i+12]==needle}
        assert len(addresses)==1
        menu.put(addresses.pop()+8,'<i',1)
    assert read_menu(menu) is None


@pytest.mark.parametrize('fault',['first_mask_disabled','second_mask_disabled','dirty_content'])
def test_current_masks_and_selected_content_keep_native_permissions(menu,fault):
    rows=menu.source['raw_render']['elements']
    masks=[r for r in rows if r['class']=='MMMLButtonElement' and r['click_event']==[0,141646]]
    offsets={k:int(v,0) if isinstance(v,str) else v for k,v in facility_ui._config()['offsets'].items()}
    if fault=='dirty_content':
        flow=next(r for r in rows if r['class']=='MMMLFlowElement' and r['layout'][1]>1500)
        menu.put(flow['ptr']+offsets['Element.dirty'],'<B',1)
    else:menu.put(masks[int(fault=='second_mask_disabled')]['control']+offsets['Control.enabled'],'<B',0)
    fact=read_menu(menu)
    assert not fact or not fact['buttons']['關閉']['usable']


@pytest.mark.parametrize('fault',['full_content','no_content','small_gap','unknown_class'])
def test_outside_region_requires_free_current_geometry(menu,monkeypatch,fault):
    captured=[];original=mmml_ui.select_outside_close
    def observe(render):captured.append(copy.deepcopy(render));return original(render)
    monkeypatch.setattr(mmml_ui,'select_outside_close',observe)
    assert read_menu(menu)
    render=captured[0];rows=render['elements'];event=render['root_control_events']['關閉']
    if fault=='unknown_class':render['element_classes'].append('MMMLUnknownInputElement')
    elif fault=='full_content':
        flow=next(r for r in rows if r['class']=='MMMLFlowElement');flow['layout']=[0,1600,0,1200]
    elif fault=='small_gap':
        flow=next(r for r in rows if r['class']=='MMMLFlowElement');flow['layout']=[0,1600,5,1190]
    else:
        for row in rows:
            if row['parent'] and row.get('click_event')!=event:row['layout']=[-9999,0,-9999,0]
    assert original(render) is None


def test_menu_formal_navigation_and_status_share_owned_outside_point(menu,monkeypatch):
    reader=install(menu,monkeypatch)
    try:
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('native menu requested image'))
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='overlay' and where.source=='direct+mem' and where.mmml_view['profile']=='quick_navigator'
        assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},None,memory_view=where.mmml_view,client_size=(1920,1440))==(960,114)
        assert node_inspect.locate_spot('overlay','关闭/X',None,memory_view=where.mmml_view,client_size=(1920,1440))==(960,114)
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader
        monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view==where.mmml_view
    finally:reader._h=None


@pytest.mark.parametrize('refused',[False,True])
def test_pre_map_menu_close_needs_no_ocr_escape_or_fixed_point(menu,monkeypatch,refused):
    reader=install(menu,monkeypatch);state=NS(shown=True,clicks=[],grabs=0)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    original=reader.read
    def stack(**kwargs):
        snap=original(**kwargs)
        if not state.shown:snap.names=['TutorialTooltipUIState']
        return snap
    monkeypatch.setattr(reader,'read',stack)
    monkeypatch.setattr(reader,'read_dialogue_ui',lambda:None)
    install_hud(monkeypatch,lambda:not state.shown,base=True)
    win=WindowInfo(123,'declared-menu',0,0,1920,1440);frame=np.zeros((1440,1920,3),np.uint8)
    def grab(*args,**kwargs):state.grabs+=1;return win,frame
    def click(window,x,y,**kwargs):
        state.clicks.append((x,y))
        if not refused:state.shown=False
        return not refused
    forbidden=lambda *a,**kw:pytest.fail('menu requested OCR, image, escape or fixed point')
    monkeypatch.setattr(maps,'_steal_focus_allowed',lambda:False)
    monkeypatch.setattr(maps,'_foreground_grab',grab);monkeypatch.setattr(maps,'_click',click)
    monkeypatch.setattr(ui_nav,'_match',forbidden)
    monkeypatch.setattr(repair_dialog,'click_skip_dialog',lambda *a,**kw:False)
    monkeypatch.setattr('mm_assist.perception.network_retry.observe_network_retry',lambda *a,**kw:None)
    monkeypatch.setattr('mm_assist.safety.input.press_escape',forbidden)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    monkeypatch.setattr('mm_assist.nav.compat.check_abort',lambda:None)
    monkeypatch.setattr(maps.time,'sleep',lambda _:None)
    try:
        maps.dismiss_pre_map_blockers(AppConfig(),win)
        assert state.clicks==[(960,114)] and state.grabs==(1 if refused else 2)
    finally:reader._h=None


@pytest.mark.parametrize('fault',['owner','identity'])
def test_explicit_menu_fact_uses_same_gate_for_navigation_and_spot(menu,fault):
    fact=read_menu(menu)
    if fault=='owner':fact['owner_kind']='other'
    else:fact['identity']=[]
    assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},None,memory_view=fact,client_size=(1920,1440)) is None
    assert node_inspect.locate_spot('overlay','关闭/X',None,memory_view=fact,client_size=(1920,1440)) is None


@pytest.mark.parametrize('native_only',[False,True])
def test_pending_menu_fact_cannot_fall_back_to_parent_page(menu,monkeypatch,native_only):
    reader=install(menu,monkeypatch)
    monkeypatch.setattr(reader,'read_quick_navigator_ui',lambda *a,**kw:None)
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('pending menu requested image'))
    try:
        where=ui_logic.resolve_navigation(np.zeros((1440,1920,3),np.uint8),reader=reader,native_only=native_only)
        assert where.node=='unknown' and where.mmml_view is None
    finally:reader._h=None


def test_map_snapshot_preserves_capture_and_tuple_without_ocr(monkeypatch):
    win=WindowInfo(123,'declared-map',0,0,1920,1440);frame=np.zeros((1440,1920,3),np.uint8)
    monkeypatch.setattr(maps,'_foreground_grab',lambda *a,**kw:(win,frame))
    monkeypatch.setattr('mm_assist.nav.compat.check_abort',lambda:None)
    result=maps.snap(AppConfig(),win)
    assert result[0] is win and result[1] is frame and result[2:]==([],None)
