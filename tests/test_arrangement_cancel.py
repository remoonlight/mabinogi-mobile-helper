import copy
import json
from pathlib import Path
import struct
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui,mmml_windows,overlay_ui,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.repair_intro import _inherited_field
from test_pre_map_pages_native import scene,page


@pytest.fixture
def captured(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/arrangement_cancel_20261209.json').read_text('utf8'))
    memory={}
    for field in row['memory_fields']:
        for i,value in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in memory or memory[address]==value
            memory[address]=value
    def read(handle,address,size):
        try:return bytes(memory[address+i] for i in range(size))
        except KeyError:return None
    def resolve(handle,ga,rva):
        assert ga==row['ga']
        return row['resolved_classes'][str(rva)]
    monkeypatch.setattr(process,'read_mem',read)
    for module in [overlay_ui,facility_ui,mmml_windows,ui_stack]:monkeypatch.setattr(module,'resolve_klass',resolve)
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('MMML cancel used image matching'))
    return NS(data=row,memory=memory,read=read)


def objects(captured):
    return _Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3,reader=captured.read))


def write(captured,address,value,kind='<Q'):
    captured.memory.update((address+i,v) for i,v in enumerate(struct.pack(kind,value)))


def read(captured,*,size=None):
    row=captured.data;diagnostics={}
    fact=overlay_ui.read_overlay(1,row['ga'],row['uiapi_rva'],*(size or (row['width'],row['height'])),
        presentation_rva=row['presentation_rva'],budget_s=3,diagnostics=diagnostics)
    return fact,diagnostics


def navigation(captured,fact=None):
    row=captured.data;fact=copy.deepcopy(row['fact'] if fact is None else fact)
    fact.setdefault('process_identity',copy.deepcopy(row['process_identity']))
    fact.setdefault('game_pid',row['game_pid'])
    stack=ui_stack.UiStackSnap(names=row['stack_names'],ready=True,sampled_ts=time.time(),process_identity=row['process_identity'])
    reader=NS(_h=1,read=lambda **kwargs:copy.deepcopy(stack),read_overlay_ui=lambda *args:copy.deepcopy(fact))
    return ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(row['width'],row['height']))


def test_captured_memory_publishes_only_cancel_and_reaches_native_navigation(captured):
    fact,diagnostics=read(captured)
    assert fact=={k:v for k,v in captured.data['fact'].items() if k not in {'game_pid','process_identity'}} and not diagnostics.get('error')
    assert set(fact['buttons'])=={'關閉'} and fact['owner_kind']=='simple_arrangement'
    where=navigation(captured,fact)
    assert where.node=='overlay' and where.source=='direct+mem'
    assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},None,memory_view=where.mmml_view,
        client_size=(captured.data['width'],captured.data['height']))==(756,1294)


@pytest.mark.parametrize('fault',['result_set','entering','player_instance','model_handle','cancel_equals_confirm','swapped_events'])
def test_changed_owner_or_event_never_publishes_cancel(captured,fault):
    o=objects(captured);identity=captured.data['fact']['identity'];_,popup,_,ui,vm,player,_=identity
    if fault=='result_set':write(captured,_inherited_field(o,popup,'resultIsSet'),1,'<B')
    elif fault=='entering':write(captured,o.field(player,'holdsEnteringGate'),1,'<B')
    elif fault=='player_instance':write(captured,o.field(player,'instance'),0)
    elif fault=='model_handle':write(captured,o.field(vm,'handle'),0)
    else:
        cancel=o.field(popup,'nameCancel');confirm=o.field(popup,'nameConfirm')
        old_cancel=o.integer(cancel);old_confirm=o.integer(confirm)
        write(captured,cancel,old_confirm,'<i')
        if fault=='swapped_events':write(captured,confirm,old_cancel,'<i')
    fact,diagnostics=read(captured)
    assert fact is None and diagnostics['error']


@pytest.mark.parametrize('fault',['missing_parent','covered','wrong_order'])
def test_only_current_inventory_popup_pair_can_publish_cancel(captured,monkeypatch,fault):
    original=overlay_ui._ui_instances
    def instances(*args):
        stacking,values=original(*args)
        if fault=='missing_parent':values.pop('EquipmentInventoryUIInstance')
        elif fault=='covered':values['UnknownPopup']=0x90000
        else:values=dict(reversed(values.items()))
        return stacking,values
    monkeypatch.setattr(overlay_ui,'_ui_instances',instances)
    fact,diagnostics=read(captured)
    assert fact is None and diagnostics['error']=='arrangement covered'


@pytest.mark.parametrize('fault',['caption','disabled','event','closing','snapshot','aspect'])
def test_cancel_requires_current_caption_geometry_and_complete_snapshot(captured,monkeypatch,fault):
    o=objects(captured);row=captured.data;identity=row['fact']['identity'];ui,vm=identity[3:5]
    off={k:int(v,0) if isinstance(v,str) else v for k,v in facility_ui._config()['offsets'].items()}
    view=facility_ui.read_owned_mmml_render(o.snapshot,row['ga'],ui,vm)
    assert view
    if fault=='caption':
        caption,=[e for e in view['render']['elements'] if e.get('text')==e.get('raw_text')=='取消']
        pointer=o.ptr(caption['ptr']+off['Text.text'])
        for i,value in enumerate('整理'.encode('utf-16-le')):captured.memory[pointer+0x14+i]=value
    elif fault in {'disabled','event'}:
        element=row['fact']['buttons']['關閉']['element']
        write(captured,element+off['Button.enabled'],0,'<B') if fault=='disabled' else write(captured,element+off['Button.click_event'],0)
    elif fault=='closing':write(captured,row['fact']['window']+off['Window.closing'],1,'<B')
    elif fault=='snapshot':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**k:False)
    fact,diagnostics=read(captured,size=(1920,1080) if fault=='aspect' else None)
    if fault=='disabled':assert fact and not fact['buttons']['關閉']['usable']
    else:assert fact is None


@pytest.mark.parametrize('fault',['stale','covered','process','controls','lost'])
def test_direct_navigation_requires_two_current_popup_facts(captured,fault):
    row=captured.data;stack=ui_stack.UiStackSnap(names=row['stack_names'],ready=True,sampled_ts=time.time(),process_identity=row['process_identity'])
    after=copy.deepcopy(stack);calls=[]
    if fault=='stale':after.sampled_ts-=10
    if fault=='covered':after.names.append('UnknownPopup')
    if fault=='process':after.process_identity={**row['process_identity'],'birth':0}
    samples=iter([stack,after])
    def current(*args):
        calls.append(args);fact=copy.deepcopy(row['fact'])
        if len(calls)==2:
            if fault=='lost':return None
            if fault=='controls':fact['buttons']['關閉']['usable']=False
        return fact
    reader=NS(_h=1,read=lambda **kwargs:next(samples),read_overlay_ui=current)
    assert ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(row['width'],row['height'])).node=='unknown'


def test_shared_overlay_reader_keeps_current_identity_gate(captured,monkeypatch):
    row=captured.data;reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._pid=row['game_pid'];reader._ga=row['ga']
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:row['game_pid'])
    calls=[]
    monkeypatch.setattr(ui_stack,'read_identity',lambda *args:calls.append(args) or row['process_identity'])
    fact=reader.read_overlay_ui(row['width'],row['height'])
    assert fact['owner_kind']=='simple_arrangement' and fact['process_identity']==row['process_identity'] and len(calls)==2


@pytest.mark.parametrize('fault',['','window','process','controls'])
def test_background_publication_reads_popup_instead_of_covered_inventory(captured,fault):
    from mm_assist.perception.scene import SceneMonitor
    row=captured.data;stack=ui_stack.UiStackSnap(names=row['stack_names'],ready=True,sampled_ts=time.time(),process_identity=row['process_identity'])
    mon=object.__new__(SceneMonitor);mon._last_win=NS(hwnd=11,width=row['width'],height=row['height'])
    calls=[]
    def current(*args):
        calls.append(args);fact=copy.deepcopy(row['fact'])
        if fault=='process':fact['process_identity']={**row['process_identity'],'birth':0}
        if fault=='controls' and len(calls)==2:fact['buttons']['關閉']['usable']=False
        if fault=='window':mon._last_win.width+=1
        return fact
    mon._stack_reader=NS(read=lambda **kwargs:copy.deepcopy(stack),read_overlay_ui=current,
        read_inventory_ui=lambda *args:pytest.fail('read covered inventory'))
    mon._stack_reuse_started=None;mon._stack_reuse_n=0
    result=mon._stack_snap()
    if fault:assert result.mmml_view is None
    else:assert result.mmml_view==row['fact'] and len(calls)==2


def test_cancel_returns_through_inventory_before_map_navigation(captured,scene):
    from mm_assist.config import AppConfig
    from mm_assist.nav.map_atlas import dismiss_pre_map_blockers
    from test_public_nav_native import fact as native_page
    fact,_=read(captured)
    scene.pages=[page('overlay',fact),page('inventory',native_page('inventory_close')),page('main_hud')]
    assert dismiss_pre_map_blockers(AppConfig(),scene.win)==scene.win
    assert [click[1:] for click in scene.clicks]==[(756,1294),(1862,58)]
    assert scene.reads==['overlay','inventory','main_hud']


@pytest.mark.parametrize('target',['inventory','main_hud'])
def test_automatic_navigation_accepts_inventory_as_cancel_destination(captured,monkeypatch,target):
    from mm_assist.life_plan.game_stop import ClientGeometry
    from mm_assist.safety import autofarm_gates
    from test_public_nav_native import fact as native_page
    row=captured.data;popup,_=read(captured);index=[0];clicks=[]
    pages=[('overlay',popup,row['stack_names']),('inventory',native_page('inventory_close'),
        ['EquipmentInventoryUIState','EquipmentInventoryUIInstance']),('main_hud',None,[])]
    def resolve(frame):
        node,fact,names=pages[index[0]]
        return ui_logic.UiWhere(node,0,0,0,'direct+mem',mmml_view=fact,stack_names=tuple(names),
            stack_ready=True,stack_sampled_ts=time.time())
    def click(*point):clicks.append(point);index[0]+=1;return True
    monkeypatch.setattr(ui_nav,'resolve_navigation',resolve)
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted',lambda:False)
    ui_nav.reset_edge_memo_for_tests();autofarm_gates.reset_stage_gates_for_tests()
    try:
        result=ui_nav.ensure_node(target,grab=lambda:ClientGeometry((1440,1920)),click=click,sleep_fn=lambda _:None)
        assert result.ok
        assert clicks==([(756,1294)] if target=='inventory' else [(756,1294),(1862,58)])
        assert not ui_nav.edge_recently_clicked('overlay_x_main_hud')
    finally:
        ui_nav.reset_edge_memo_for_tests();autofarm_gates.reset_stage_gates_for_tests()
