import json
from pathlib import Path

import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui,overlay_ui
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo
from test_cash_shop_native import install,replay


@pytest.fixture
def abyss(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/abyss_select_20261210.json').read_text('utf8'))
    assert source['valid'] and source['same_process'] and source['same_stack']
    assert source['source']==source['source_after'] and source['stop_before']==source['stop_after']
    assert source['input_count']==source['screenshots']==0
    return replay(monkeypatch,source)


def read(abyss,size=(1920,1440)):
    s=abyss.source
    return overlay_ui.read_overlay(1,s['ga'],s['rvas']['UIAPI'],*size,
        presentation_rva=s['rvas']['PresentationSingleton'],budget_s=3)


@pytest.mark.parametrize('size,point',[((1920,1440),(1862,58)),((1280,960),(1242,38))])
def test_owned_current_close_uses_mmml_geometry(abyss,monkeypatch,size,point):
    fact=read(abyss,size)
    assert fact['owner_kind']=='abyss_select' and fact['present']
    assert fact['buttons']['關閉']==abyss.source['fact']['buttons']['關閉']
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('image matching'))
    assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},None,memory_view=fact,client_size=size)==point


@pytest.mark.parametrize('fault',['component_ui','component_state','state','player','vm','entering',
    'template','back_disabled','disabled','execute','dirty','geometry','root_reference','snapshot'])
def test_rebound_or_unready_close_cannot_authorize_input(abyss,monkeypatch,fault):
    m=abyss;o=m.o;ids=m.source['fact']['identity'];_,instance,state,component,ui,vm,player=ids
    hit=m.source['fact']['buttons']['關閉'];off={k:int(v,0) for k,v in facility_ui._config()['offsets'].items()}
    if fault=='component_ui':m.put(o.field(component,'uiHandle'),'<Q',vm)
    elif fault=='component_state':m.put(o.field(component,'uiState'),'<Q',instance)
    elif fault=='state':m.put(_inherited_field(o,instance,'<UIState>k__BackingField'),'<Q',instance)
    elif fault=='player':m.put(o.field(player,'instance'),'<Q',component)
    elif fault=='vm':m.put(o.field(vm,'handle'),'<Q',instance)
    elif fault=='entering':m.put(o.field(player,'holdsEnteringGate'),'<B',1)
    elif fault=='template':m.put(o.ptr(_inherited_field(o,instance,'strTemplateName'))+0x14,'<H',ord('X'))
    elif fault=='back_disabled':m.put(o.field(ui,'shouldDisableBackButton'),'<B',1)
    elif fault=='disabled':m.put(hit['control']+off['Control.enabled'],'<B',0)
    elif fault=='execute':m.put(hit['control']+off['Control.can_execute'],'<BB',1,0)
    elif fault=='dirty':m.put(hit['element']+off['Element.dirty'],'<B',1)
    elif fault=='geometry':m.put(hit['element']+off['Element.layout'],'<ffff',0,1600,0,1200)
    elif fault=='root_reference':
        import struct
        a=m.source['selected_view']['render']['root_attributes'][0]
        needle=struct.pack('<iBBHi',a['name_id'],a['type'],a['aux_high'],a['aux_low'],a['i32'])
        addresses={r['address']+i for r in m.source['checked_fields'] for raw in [bytes.fromhex(r['hex'])]
            for i in range(len(raw)-11) if raw[i:i+12]==needle}
        address,=addresses;m.put(address+8,'<i',-1)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    fact=read(m)
    assert not fact or not fact['buttons']['關閉']['usable']


def test_status_navigation_and_inspection_share_current_owner(abyss,monkeypatch):
    reader=install(abyss,monkeypatch)
    try:
        monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('image matching'))
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='overlay' and where.mmml_view['owner_kind']=='abyss_select'
        assert node_inspect.locate_spot('overlay','关闭/X',None,memory_view=where.mmml_view,client_size=(1920,1440))==(1862,58)
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader
        monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view==where.mmml_view
    finally:reader._h=None


@pytest.mark.parametrize('fault',['covered','missing_state','invisible','size'])
def test_page_visibility_and_stack_must_match_current_window(abyss,monkeypatch,fault):
    if fault in {'covered','missing_state'}:
        from mm_assist.memory.readers import ui_stack
        original=ui_stack._read_current_state_stacks
        def stack(*a,**kw):
            stacks,names,category,states=original(*a,**kw)
            if fault=='covered':names.append('InventoryUIInstance')
            else:states.pop('AbyssDungeonSelectUIState',None)
            return stacks,names,category,states
        monkeypatch.setattr(ui_stack,'_read_current_state_stacks',stack)
    elif fault=='invisible':
        original=overlay_ui.read_mmml_windows
        def windows(*a,**kw):
            fact=original(*a,**kw)
            for row in fact['windows']:row['visible']=False
            return fact
        monkeypatch.setattr(overlay_ui,'read_mmml_windows',windows)
    fact=read(abyss,(1920,1080) if fault=='size' else (1920,1440))
    assert not fact or not fact['buttons']['關閉']['usable']
