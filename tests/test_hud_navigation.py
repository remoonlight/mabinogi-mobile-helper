import copy,time
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.memory.readers import hud_icons,ui_stack
from mm_assist.life_plan import node_inspect as ni
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.perception.scene import SceneMonitor
from test_hud_owner import arena


def fact(monkeypatch):
    source,reader,_,_=arena(monkeypatch)
    value=hud_icons.read_hud_ui(1,source['ga'],reader._priority['FrameworkSingleton'],1920,1440,budget_s=3)
    assert value
    return source,value


def view(native):
    return NS(ui_stack_names=['TutorialTooltipUIState'],ui_stack_ready=True,ui_stack_ts=time.time(),
              ui_stack_error='',mmml_view=native)


def forbid_pixels(monkeypatch):
    def forbidden(*a,**kw):pytest.fail('current HUD fact used image/OCR')
    monkeypatch.setattr(ui_logic,'_main_hud_confirmed',forbidden)
    monkeypatch.setattr(ui_nav,'_hud_xy',forbidden)
    for module,name in [('mm_assist.life_execute.repair_dialog','npc_dialog_visible')]:
        monkeypatch.setattr(module+'.'+name,forbidden)


def test_real_hud_geometry_reaches_page_marker_and_navigation_without_pixels(monkeypatch):
    source,native=fact(monkeypatch);forbid_pixels(monkeypatch);image=ClientGeometry((1440,1920))
    assert native['src']=='unity_prefab' and native['profile']=='hud'
    result=ni.compute_inspect(None,view=view(native),spot='菜单',client_size=(1920,1440))
    assert result['node']=='main_hud' and result['hud_mem'] and result['xy']==(1618,58)
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0
    assert ni.locate_spot('main_hud','背包',None,memory_view=native,client_size=(1920,1440))==(1621,1343)
    for eid,expected in [('main_hud_menu_system_menu',(1618,58)),('main_hud_bag_inventory',(1621,1343))]:
        assert ui_nav.locate_edge({'id':eid},image,memory_view=native)==expected
    identity=source['identity'];native['process_identity']=identity
    stack=ui_stack.UiStackSnap(names=['TutorialTooltipUIState'],ready=True,sampled_ts=time.time(),process_identity=identity)
    calls=[]
    reader=NS(_h=1,read=lambda *a, **kw:copy.deepcopy(stack),read_hud_ui=lambda *a:calls.append(a) or copy.deepcopy(native))
    where=ui_logic.resolve_navigation(image,reader=reader)
    assert where.node=='main_hud' and where.source=='direct+mem' and where.mmml_view==native
    assert calls==[(1920,1440)]*2


def test_shortcut_does_not_replace_the_crafting_or_map_entry(monkeypatch):
    _,native=fact(monkeypatch);calls=[]
    monkeypatch.setattr(ui_nav,'_hud_xy',lambda frame,eid,**kw:calls.append(eid) or (20,30))
    for eid in ('main_hud_craft_craft_hub','main_hud_map_dunbarton'):
        assert ui_nav.locate_edge({'id':eid},None,memory_view=native)==(20,30)
    assert calls==['craft','map']


@pytest.mark.parametrize('change',['process','stale','controls','overlay','lost','error'])
def test_direct_navigation_discards_changed_hud_facts(monkeypatch,change):
    source,native=fact(monkeypatch);forbid_pixels(monkeypatch);native['process_identity']=source['identity']
    stack=ui_stack.UiStackSnap(names=['TutorialTooltipUIState'],ready=True,sampled_ts=time.time(),process_identity=source['identity'])
    after=copy.deepcopy(stack)
    if change=='process':after.process_identity={**source['identity'],'birth':0}
    if change=='stale':after.sampled_ts-=10
    if change=='overlay':after.names.append('SideNavigationUIInstance')
    if change=='error':after.error='reused'
    samples=iter([stack,after]);calls=[]
    def read_native(*args):
        calls.append(args);result=copy.deepcopy(native)
        if len(calls)==2:
            if change=='lost':return None
            if change=='controls':result['buttons']['選單']['usable']=False
        return result
    reader=NS(_h=1,read=lambda *a, **kw:next(samples),read_hud_ui=read_native)
    assert ui_logic.resolve_navigation(ClientGeometry((1440,1920)),reader=reader).node=='unknown'


@pytest.mark.parametrize('change',['','birth','selected'])
def test_shared_hud_api_uses_existing_process_gate_and_identity(monkeypatch,change):
    source,owner,_,_=arena(monkeypatch);identity=source['identity'];calls=[]
    def read_identity(*args):
        calls.append(args)
        return {**identity,'birth':0} if change=='birth' and len(calls)>1 else identity
    monkeypatch.setattr(ui_stack,'read_identity',read_identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:123 if change=='selected' else identity['pid'])
    reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._pid=identity['pid'];reader._ga=source['ga']
    diagnostics={};native=reader.read_hud_ui(1920,1440,diagnostics=diagnostics)
    if change:
        assert native is None and diagnostics['error'] in {'selected_process_changed','process_binding_changed'}
    else:
        assert native['profile']=='hud' and native['process_identity']==identity
        assert native['buttons']['選單']['rect'][1]==0 and len(calls)==2


@pytest.mark.parametrize('change',['overlay','stale','identity','error','hidden','disabled','wrong_size'])
def test_hud_marker_rejects_invalid_or_covered_current_fact(monkeypatch,change):
    _,native=fact(monkeypatch);v=view(native)
    if change=='overlay':v.ui_stack_names.append('SideNavigationUIInstance')
    elif change=='stale':v.ui_stack_ts-=10
    elif change=='identity':native['identity'][0]=0
    elif change=='error':v.ui_stack_error='reused'
    elif change=='hidden':native['buttons']['選單']['present']=False
    elif change=='disabled':native['buttons']['選單']['usable']=False
    else:native['screen_size']=[1920,1080]
    valid=ni._marker_view(v)
    assert ni.locate_spot('main_hud','菜单',None,memory_view=valid or {'error':'native_required'},client_size=(1920,1440)) is None


@pytest.mark.parametrize('change',['stack','process','controls','window','stale'])
def test_background_hud_publication_requires_two_current_matching_samples(monkeypatch,change):
    source,native=fact(monkeypatch);identity=source['identity'];native['process_identity']=identity
    stack=ui_stack.UiStackSnap(names=['TutorialTooltipUIState'],ready=True,sampled_ts=time.time(),process_identity=identity)
    after=copy.deepcopy(stack)
    if change=='stack':after.names.append('UnknownPopupUIState')
    if change=='process':after.process_identity={**identity,'pid':123}
    if change=='stale':stack.sampled_ts=after.sampled_ts=time.time()-10
    mon=object.__new__(SceneMonitor);mon._last_win=NS(hwnd=123,width=1920,height=1440)
    calls=[]
    def read_native(*args):
        calls.append(args);result=copy.deepcopy(native)
        if change=='controls' and len(calls)==2:result['buttons']['選單']['usable']=False
        if change=='window':mon._last_win.width+=1
        return result
    mon._stack_reader=NS(read=lambda *a, **kw:after if kw.get('force') else stack,read_hud_ui=read_native)
    mon._stack_reuse_started=None;mon._stack_reuse_n=0
    assert mon._stack_snap().mmml_view is None


def test_background_hud_fact_survives_state_payload_roundtrip(monkeypatch,tmp_path):
    from mm_assist.memory.readers.scene import MemSceneInfo
    from mm_assist.perception.state_ui import build_state_ui_payload,read_state_ui
    import json
    source,native=fact(monkeypatch);native['process_identity']=source['identity']
    stack=ui_stack.UiStackSnap(names=['TutorialTooltipUIState'],ready=True,sampled_ts=time.time(),process_identity=source['identity'])
    mon=object.__new__(SceneMonitor);mon._last_win=NS(hwnd=123,width=1920,height=1440)
    mon._stack_reader=NS(read=lambda *a, **kw:copy.deepcopy(stack),read_hud_ui=lambda *a:copy.deepcopy(native))
    mon._stack_reuse_started=None;mon._stack_reuse_n=0
    ms=MemSceneInfo();mon._bind_stack(ms)
    assert ms.mmml_view==native
    payload=build_state_ui_payload(NS(),ms,pid=123);(tmp_path/'logs').mkdir()
    (tmp_path/'logs/state_watch_ui.json').write_text(json.dumps(payload),'utf8')
    monkeypatch.setattr('mm_assist.perception.state_ui._pid_alive',lambda *a:True)
    current=read_state_ui(root=tmp_path)
    assert ni.compute_inspect(None,view=current,spot='菜单',client_size=(1920,1440))['xy']==(1618,58)
