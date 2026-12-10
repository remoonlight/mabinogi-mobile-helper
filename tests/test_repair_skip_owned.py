import pytest
import json
from pathlib import Path
import struct
import time

from mm_assist.memory import process
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers import repair_ui, ui_stack
from mm_assist.life_execute import repair_dialog
from test_repair_controls_memory import synthetic_controls
from test_repair_controls_native import install_controls
from test_repair_equipped_native import equipped, WIN
from test_repair_keyword_native import keywords


@pytest.fixture
def owned(monkeypatch):
    s=synthetic_controls(monkeypatch,'skip')
    callback=s.o.link(s.component,'onSkipped')
    state=s.obj('SkipButtonUIState',{'Text':('Q',s.caption),'EventType':('i',1),'OnSkipped':('Q',callback)})
    s.state=state
    s.names=['HudUIStepState','DialogueInteractionUIState','SkipCircleUIState','SkipButtonUIState',
             'DialogueHistoryButtonUIState','TutorialTooltipUIState']
    s.states={'SkipButtonUIState':[state]}
    s.components={'SkipButtonUIComponent':[s.component]}
    monkeypatch.setattr(repair_ui,'_ui_instances',lambda *a,**kw:(s.identity[0],{}))
    monkeypatch.setattr(ui_stack,'_read_current_state_stacks',lambda *a,**kw:({},s.names,None,s.states))
    monkeypatch.setattr('mm_assist.memory.readers.system_containers.current_entity_components',
                        lambda *a,**kw:(s.components,{}))
    return s


def read_owned():
    return repair_ui.read_repair(1,1,1,1920,1440,budget_s=2,framework_rva=1,presentation_rva=1)


def test_active_owned_skip_without_stacking_player_publishes_bound_control(owned):
    native=read_owned()
    assert native['profile']=='repair_skip' and native['present']
    assert native['identity']==[owned.identity[0],owned.state,*owned.identity[2:]]
    assert native['buttons'][repair_ui.SKIP]['usable']
    assert native['buttons'][repair_ui.SKIP]['rect']==owned.source['fact']['buttons']['重新嘗試']['rect']


@pytest.mark.parametrize('fault',['wrong_event','wrong_text','wrong_callback','hidden','no_callback',
    'duplicate_state','duplicate_component','wrong_component','covered'])
def test_missing_or_unbound_owned_skip_never_publishes_usable_control(owned,fault):
    s=owned
    if fault=='wrong_event':s.set(s.state,'EventType',2)
    elif fault=='wrong_text':s.set(s.state,'Text',0)
    elif fault=='wrong_callback':s.set(s.state,'OnSkipped',s.obj('Action`1',{}))
    elif fault=='hidden':s.set(s.component,'isHiding',True)
    elif fault=='no_callback':s.set(s.component,'onSkipped',0)
    elif fault=='duplicate_state':s.states['SkipButtonUIState']*=2
    elif fault=='duplicate_component':s.components['SkipButtonUIComponent']*=2
    elif fault=='wrong_component':s.components['SkipButtonUIComponent']=[]
    elif fault=='covered':s.names.append('UnknownPopup')
    native=read_owned()
    assert native is None or not native['present']


def test_inactive_owned_state_does_not_require_or_publish_old_component(owned,monkeypatch):
    owned.states.clear();owned.names.remove('SkipButtonUIState')
    monkeypatch.setattr('mm_assist.memory.readers.system_containers.current_entity_components',
                        lambda *a,**kw:pytest.fail('inactive state must not inspect old component'))
    assert not read_owned()['present']


def test_disabled_owned_skip_stays_visible_without_authorizing_input(owned):
    owned.set(owned.enabled_data,'Interatable',False)
    native=read_owned()
    assert native['present'] and not native['buttons'][repair_ui.SKIP]['usable']


def test_real_dialogue_companion_states_allow_exact_bound_skip_control(equipped,monkeypatch):
    state=install_controls('skip',equipped,monkeypatch)
    factory=ui_stack.shared_ui_stack_reader
    def reader():
        r=factory();original=r.read
        def stack(**kwargs):
            s=original(**kwargs)
            s.names=['HudUIStepState','DialogueInteractionUIState','SkipCircleUIState','SkipButtonUIState',
                     'DialogueHistoryButtonUIState','TutorialTooltipUIState']
            return s
        r.read=stack
        return r
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',reader)
    assert repair_dialog.click_skip_dialog(WIN,[],None)=='跳過對話'
    assert state.clicks==[(1050,620)]


@pytest.fixture
def recorded_skip(monkeypatch):
    from mm_assist.memory.readers import system_containers
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/repair_skip_owned_20261207.json').read_text('utf8'))
    data={}
    for field in row['memory_fields']:
        for i,b in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==b
            data[address]=b
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def klass(handle,ga,rva):return row['klasses'][str(rva)]
    monkeypatch.setattr(process,'read_mem',read)
    for module in (repair_ui,ui_stack,system_containers):monkeypatch.setattr(module,'resolve_klass',klass)
    def put(address,fmt,*values):
        for i,b in enumerate(struct.pack(fmt,*values)):data[address+i]=b
    return row,put


def read_recorded(row):
    return repair_ui.read_repair(1,row['ga'],row['rvas']['UIAPI'],1920,1440,budget_s=3,
        framework_rva=row['rvas']['FrameworkSingleton'],presentation_rva=row['rvas']['PresentationSingleton'])


def test_current_real_owned_component_state_and_geometry_replay_without_stacking_player(recorded_skip):
    row,_=recorded_skip
    native=read_recorded(row)
    assert native and native['present'] and native['owner_kind']=='current_state_component'
    assert native['identity']==row['fact']['identity'] and native['model_identity']==row['fact']['model_identity']
    assert native['buttons']==row['fact']['buttons']
    assert native['buttons']['跳過對話']['rect']==pytest.approx([1701.637456,28.799973,170.362507,57.600002])


def test_guarded_public_reader_publishes_current_real_owned_skip(recorded_skip,monkeypatch):
    row,_=recorded_skip
    r=ui_stack.Il2CppUiStackReader();r._h=1;r._ga=row['ga'];r._pid=row['fact']['game_pid']
    identity=row['fact']['process_identity']
    monkeypatch.setattr(r,'_ensure',lambda:True)
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:r._pid)
    try:
        diagnostics={};native=r.read_repair_ui(1920,1440,diagnostics=diagnostics)
        assert native==row['fact'] and not diagnostics
    finally:r._h=None


def test_keyword_entry_keeps_exact_current_control_with_dialogue_history_chrome(keywords,monkeypatch):
    factory=ui_stack.shared_ui_stack_reader
    def reader():
        r=factory();original=r.read
        def stack(**kwargs):
            s=original(**kwargs)
            s.names+=['DialogueInteractionUIState','DialogueHistoryButtonUIState','SkipCircleUIState']
            return s
        r.read=stack
        return r
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',reader)
    assert repair_dialog.locate_repair_entry_click(WIN,[],None)==(1050,620,'修理')


@pytest.mark.parametrize('injected',[True,False])
def test_repair_preparation_keeps_current_skip_page_for_dialogue_executor(monkeypatch,injected):
    from mm_assist.life_execute import ui_act,ui_logic,ui_nav
    frame=ClientGeometry((1440,1920))
    def resolve(image):
        return ui_logic.UiWhere('dialog_skip',1,1,None,'fixture',stack_ready=True,
            stack_sampled_ts=time.time(),stack_names=['DialogueInteractionUIState','SkipButtonUIState'])
    monkeypatch.setattr(ui_logic,'resolve_navigation',resolve)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_act,'stack_has_common_popup',lambda **kw:False)
    monkeypatch.setattr(ui_act,'inspect_is_menu',lambda:False)
    monkeypatch.setattr(ui_nav,'_verify_late_edges',lambda *a,**kw:None)
    monkeypatch.setattr(ui_nav,'ensure_node',lambda *a,**kw:pytest.fail('valid skip page must stay for repair dialogue'))
    monkeypatch.setattr(repair_dialog,'npc_end_dialog_visible',lambda *a:False)
    monkeypatch.setattr(repair_dialog,'npc_goodbye_visible',lambda *a:False)
    result=ui_act.prepare_to('main_hud',grab=lambda:frame,
        click=lambda *a:pytest.fail('preparation must not input on skip page'),allow_dialog=True,
        **({'resolve':resolve} if injected else {}))
    assert result.ok and result.status=='at_node' and result.message=='dialog'


@pytest.mark.parametrize('fault',['callback','state_event','revive_active'])
def test_real_current_state_or_callback_fault_blocks_repair_skip(recorded_skip,fault):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    row,put=recorded_skip
    o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    state=row['fact']['identity'][1]
    if fault=='callback':put(o.field(state,'OnSkipped'),'<Q',0)
    elif fault=='state_event':put(o.field(state,'EventType'),'<i',2)
    else:
        _,_,_,states=ui_stack._read_current_state_stacks(o.snapshot,row['ga'],row['rvas']['PresentationSingleton'])
        put(states['ReviveUIState'][0]+0x10,'<?',True)
    assert read_recorded(row) is None
