import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import repair_ui, ui_stack, system_containers, repair_intro
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.life_execute import repair_dialog, attendance
from mm_assist.safety import autofarm_gates, lease
from test_repair_equipped_native import WIN


@pytest.fixture
def current(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/attendance_intro_current_20261208.json').read_text('utf8'))
    data={}
    for field in row['memory_fields']:
        for i,b in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==b
            data[address]=b
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    for module in (repair_ui,ui_stack,system_containers):
        monkeypatch.setattr(module,'resolve_klass',lambda h,ga,rva:row['klasses'][str(rva)])
    def put(address,fmt,*values):
        for i,b in enumerate(struct.pack(fmt,*values)):data[address+i]=b
    return row,put


@pytest.fixture
def reward(monkeypatch,request):
    filename=getattr(request,'param','attendance_reward_current_20261208.json')
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls'/filename).read_text('utf8'))
    data={}
    for field in row['memory_fields']:
        for i,b in enumerate(bytes.fromhex(field['hex'])):
            address=field['address']+i
            assert address not in data or data[address]==b
            data[address]=b
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    for module in (repair_ui,ui_stack,system_containers):
        monkeypatch.setattr(module,'resolve_klass',lambda h,ga,rva:row['klasses'][str(rva)])
    def put(address,fmt,*values):
        for i,b in enumerate(struct.pack(fmt,*values)):data[address+i]=b
    return row,put


def read_reward(row):
    return repair_ui.read_repair(1,row['ga'],row['rvas']['UIAPI'],1920,1440,budget_s=3,
        framework_rva=row['rvas']['FrameworkSingleton'],presentation_rva=row['rvas']['PresentationSingleton'],
        attendance_skip=True)


def test_current_reward_skip_uses_owned_top_slot_and_native_geometry(reward):
    row,_=reward
    expected={k:v for k,v in row['fact'].items() if k not in ('game_pid','process_identity')}
    assert read_reward(row)==expected
    assert read(row) is None
    assert expected['buttons']['跳過']['usable']


@pytest.mark.parametrize('fault',['showing','opened','destroyed','sequence','daily','top_slot',
    'title','disposed','raycast','expired','disabled'])
def test_reward_skip_rejects_unbound_or_unavailable_daily_page(reward,monkeypatch,fault):
    row,put=reward;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    _,instance,state,component,ui,top,raw=row['fact']['identity']
    daily,data,title,wrapper,states=row['fact']['model_identity']
    if fault=='showing':put(o.field(instance,'showing'),'<?',False)
    if fault=='opened':put(o.field(component,'isOpened'),'<?',False)
    if fault=='destroyed':put(o.field(o.link(component,'uiResourceScope'),'isDestroyed'),'<?',True)
    if fault=='sequence':put(o.field(ui,'isSequenceSkip'),'<?',True)
    if fault=='daily':put(o.field(daily,'<IsPlayingAttendanceSequence>k__BackingField'),'<?',False)
    if fault=='top_slot':put(o.field(top,'uiSlot'),'<Q',ui)
    if fault=='title':put(title+0xe0,'<Q',0)
    if fault=='disposed':put(o.field(o.link(wrapper,'virtualObject'),'<IsDisposed>k__BackingField'),'<?',True)
    if fault=='raycast':put(row['fact']['buttons']['跳過']['graphic']+0x4a,'<?',False)
    if fault=='expired':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    if fault=='disabled':put(o.field(data,'CanSkip'),'<?',False)
    result=read_reward(row)
    if fault in ('disabled','raycast'):
        assert result is None or not result['buttons']['跳過']['usable']
    else:assert result is None


@pytest.mark.parametrize('reward',['attendance_result_current_20261208.json'],indirect=True)
@pytest.mark.parametrize('fault',['none','inactive','reserved','modal','destroyed','hidden','binding','disabled','expired'])
def test_daily_result_confirmation_requires_current_bound_button(reward,monkeypatch,fault):
    row,put=reward;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    _,instance,component,ui,slot,control,button=row['fact']['identity']
    if fault=='inactive':put(o.field(component,'isActive'),'<?',False)
    if fault=='reserved':put(o.field(component,'isShowReserved'),'<?',True)
    if fault=='modal':put(o.field(component,'isModalOpened'),'<?',True)
    if fault=='destroyed':put(o.field(o.link(component,'uiResourceScope'),'isDestroyed'),'<?',True)
    if fault=='hidden':put(o.field(control,'isShowState'),'<?',False)
    if fault=='binding':put(o.field(button,'uiSlot'),'<Q',ui)
    if fault=='disabled':put(o.field(button,'enabled'),'<?',False)
    if fault=='expired':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    result=read_reward(row)
    if fault=='none':
        expected={k:v for k,v in row['fact'].items() if k not in ('game_pid','process_identity')}
        assert result==expected
    elif fault=='disabled':assert not result['buttons']['確認']['usable']
    else:assert result is None


def read(row, **kwargs):
    return repair_ui.read_repair(1,row['ga'],row['rvas']['UIAPI'],1920,1440,budget_s=3,
        framework_rva=row['rvas']['FrameworkSingleton'],presentation_rva=row['rvas']['PresentationSingleton'],
        intro=True,**kwargs)


def test_daily_only_current_attendance_action_and_native_click_chain_replay(current):
    row,_=current
    expected={k:v for k,v in row['fact'].items() if k not in ('game_pid','process_identity')}
    assert read(row,attendance_intro=True)==expected
    assert read(row) is None
    assert expected['buttons'][repair_intro.ATTENDANCE_ADVANCE]['rect']==pytest.approx([0,0,1920,1440],abs=.001)


def test_guarded_attendance_reader_keeps_repair_profile_separate(current,monkeypatch):
    row,_=current;r=ui_stack.Il2CppUiStackReader();r._h=1;r._pid=20688;r._ga=row['ga']
    monkeypatch.setattr(r,'_ensure',lambda:True)
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:row['fact']['process_identity'])
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:20688)
    try:
        assert r.read_attendance_intro_ui(1920,1440)==row['fact']
        assert r.read_repair_intro_ui(1920,1440) is None
    finally:r._h=None


@pytest.mark.parametrize('fault',['inactive','wrong_type','wrong_action','keywords','requested','writing',
    'speaker','source','callback','raycast','destroyed','expired'])
def test_daily_advance_rejects_unready_or_unbound_one_time_scene(current, monkeypatch, fault):
    row,put=current;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    _,_,component,ui,slot,shield,target=row['fact']['identity']
    player,play,data,spot,go,action=row['fact']['model_identity']
    panel=o.link(ui,'panelControl')
    if fault=='inactive':put(o.field(player,'<IsActive>k__BackingField'),'<?',False)
    if fault=='wrong_type':put(o.field(player,'<DialoguePlayType>k__BackingField'),'<i',2)
    if fault=='wrong_action':put(o.field(play,'<DialogueAction>k__BackingField'),'<Q',ui)
    if fault=='keywords':put(o.field(player,'<HasKeywords>k__BackingField'),'<?',True)
    if fault=='requested':put(o.field(player,'<IsRequested>k__BackingField'),'<?',True)
    if fault=='writing':put(o.field(o.link(panel,'typewriterEffect'),'waitTime'),'<f',1.)
    if fault=='speaker':put(o.field(component,'currentSpeakerId'),'<i',0)
    if fault=='source':put(o.field(component,'sourceGroup'),'<Q',0)
    if fault=='callback':put(repair_intro._inherited_field(o,action,'m_target'),'<Q',component)
    if fault=='raycast':put(row['fact']['buttons'][repair_intro.ATTENDANCE_ADVANCE]['graphic']+0x4a,'<?',False)
    if fault=='destroyed':put(o.field(o.link(component,'uiResourceScope'),'isDestroyed'),'<?',True)
    if fault=='expired':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    assert read(row,attendance_intro=True) is None


def test_attendance_advance_is_not_repeated_on_unchanged_scene(current,monkeypatch):
    row,_=current;clicks=[]
    monkeypatch.setattr(repair_dialog,'_repair_control_view',lambda *a,**kw:copy.deepcopy(row['fact']))
    monkeypatch.setattr(repair_dialog,'click_client',lambda *a,**kw:clicks.append(a) or True)
    autofarm_gates.reset_stage_gates_for_tests()
    try:
        assert repair_dialog._click_repair_control(WIN,'attendance_intro')
        assert repair_dialog._click_repair_control(WIN,'attendance_intro') is None
        assert len(clicks)==1
    finally:autofarm_gates.reset_stage_gates_for_tests()


@pytest.mark.parametrize('change',['none','paused','new_run','new_item'])
def test_daily_handler_preserves_plan_and_owns_only_missing_production_scope(monkeypatch, change):
    from contextlib import nullcontext
    from mm_assist.life_plan import controller
    from mm_assist.safety import input as inputs
    item=object();state=NS(running=True,paused=False,current=item,life_started_at=1000)
    current=NS(**vars(state))
    if change=='paused':current.paused=True
    if change=='new_run':current.life_started_at=1001
    if change=='new_item':current.current=object()
    monkeypatch.setattr(controller,'get_controller',lambda:current)
    monkeypatch.setattr(controller,'set_current_action',lambda *a,**kw:None)
    monkeypatch.setattr(repair_dialog,'_repair_control_view',lambda *a,**kw:object())
    monkeypatch.setattr(attendance,'_preserve_daily_input',lambda *a:True)
    monkeypatch.setattr('mm_assist.perception.process_sense._memory_facility_button',lambda *a,**kw:{'ok':True})
    monkeypatch.setattr(inputs,'foreground_input_scope',lambda *a,**kw:nullcontext())
    calls=[]
    def click(*args):
        assert lease.in_production_mode()
        calls.append(args)
        return '繼續出席對話'
    monkeypatch.setattr(repair_dialog,'_click_repair_control',click)
    lease.production_mode(False)
    assert attendance.handle_attendance(WIN,state)
    assert len(calls)==(1 if change=='none' else 0)
    assert not lease.in_production_mode()
    assert state.current is item and state.life_started_at==1000


@pytest.mark.parametrize('win',[None,NS(hwnd=0,width=1920,height=1440),NS(hwnd=1)])
def test_invalid_window_never_reads_or_dispatches_attendance(monkeypatch,win):
    monkeypatch.setattr(repair_dialog,'_repair_control_view',lambda *a,**kw:pytest.fail('invalid window read'))
    assert not attendance.handle_attendance(win,object())


@pytest.mark.parametrize('pointer_wait',[False,True])
def test_pump_handles_attendance_before_business_without_bypassing_pointer_yield(monkeypatch,pointer_wait):
    import inspect
    from mm_assist.life_plan import bar_ui, controller, execute
    from mm_assist.life_execute import ui_act
    item=NS(id='p1',kind='feed');pending=object();queue=[item]
    state=NS(running=True,current=item,life_started_at=1000,pending_action=pending,queue=queue)
    monkeypatch.setattr(controller,'select_ready_current',lambda:state)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(repair_dialog,'handle_life_dialog_skip',lambda *a:False)
    monkeypatch.setattr(bar_ui,'_INPUT_YIELD',((1000,'p1'),time.monotonic()+10) if pointer_wait else None)
    seen=[]
    monkeypatch.setattr(attendance,'handle_attendance',lambda w,s:seen.append(s) or True)
    monkeypatch.setattr(execute,'try_execute',lambda *a,**kw:pytest.fail('attendance dispatched business action'))
    inspect.unwrap(bar_ui.pump_life_once)(None,WIN)
    assert seen==([] if pointer_wait else [state])
    assert state.pending_action is pending and state.queue is queue and state.current is item






def test_actual_greeting_never_publishes_inactive_attendance_skip(current):
    row,_=current
    native=read(row,attendance_skip=True)
    assert native and not native['present']


def test_one_time_intro_preserves_raw_read_evidence_before_dispatch(current,monkeypatch):
    row,_=current;evidence={};snapshots=[];original=repair_ui.MemorySnapshot
    def recorded(*args,**kwargs):
        snapshot=original(*args,**kwargs);snapshots.append(snapshot);return snapshot
    monkeypatch.setattr(repair_ui,'MemorySnapshot',recorded)
    assert read(row,attendance_intro=True,evidence=evidence)['present']
    assert evidence['ga']==row['ga'] and evidence['rvas']==row['rvas']
    assert len(snapshots)==1 and snapshots[0].checked
    assert evidence['memory_fields']==[{'address':address,'hex':raw.hex()} for (address,size),raw in snapshots[0].checked.items()]


def test_daily_attempt_reservation_preserves_first_image_and_native_fields(monkeypatch,tmp_path):
    import numpy as np
    from mm_assist.life_plan import game_stop,controller
    import mm_assist.config as config
    monkeypatch.setattr(config,'ROOT',tmp_path)
    monkeypatch.setattr(controller,'_latest_daily_reset',lambda now:1000)
    captures=[]
    monkeypatch.setattr(game_stop,'_capture',lambda *a:game_stop.ClientGeometry((1440,1920)))
    monkeypatch.setattr(game_stop,'_capture_evidence',lambda *a:captures.append(a) or np.zeros((1440,1920,3),np.uint8))
    fact={'game_pid':99,'profile':'attendance_intro'};state=NS(life_started_at=2000)
    evidence={'memory_fields':[{'address':100,'hex':'1234'}]}
    assert attendance._preserve_daily_input(WIN,fact,state,evidence,'attendance_intro')
    assert not attendance._preserve_daily_input(WIN,fact,state,evidence,'attendance_intro')
    assert len(captures)==1
    folder=tmp_path/'logs/life_attendance/1000'
    saved=json.loads(next(folder.glob('*_native.json')).read_text('utf8'))
    assert saved['memory_fields']==evidence['memory_fields'] and saved['fact']==fact
    assert Path(saved['source_image']).is_file()
    reserved=json.loads(next(folder.glob('*_attempt.json')).read_text('utf8'))
    assert reserved['status']=='reserved_before_dispatch'
    changed={**fact,'dialogue_text':'下一句已核验的出席对话'}
    assert attendance._preserve_daily_input(WIN,changed,state,evidence,'attendance_intro')
    assert not attendance._preserve_daily_input(WIN,changed,state,evidence,'attendance_intro')
    assert len(captures)==2


def test_missing_native_evidence_cannot_reserve_or_dispatch_daily_event(monkeypatch,tmp_path):
    import mm_assist.config as config
    monkeypatch.setattr(config,'ROOT',tmp_path)
    with pytest.raises(RuntimeError,match='native evidence missing'):
        attendance._preserve_daily_input(WIN,{'game_pid':99},NS(life_started_at=2000),{},'attendance_intro')
    assert not (tmp_path/'logs').exists()


def test_disabled_daily_button_does_not_consume_once_only_attempt(current,monkeypatch):
    from mm_assist.life_plan import controller
    row,_=current;fact=copy.deepcopy(row['fact'])
    fact['buttons'][repair_intro.ATTENDANCE_ADVANCE]['usable']=False
    item=object();state=NS(running=True,paused=False,current=item,life_started_at=1000)
    monkeypatch.setattr(controller,'get_controller',lambda:state)
    monkeypatch.setattr(controller,'set_current_action',lambda *a,**kw:None)
    monkeypatch.setattr(repair_dialog,'_repair_control_view',lambda win,profile,**kw:fact if profile=='attendance_intro' else None)
    monkeypatch.setattr(attendance,'_preserve_daily_input',lambda *a:pytest.fail('disabled button reserved attempt'))
    monkeypatch.setattr(repair_dialog,'_click_repair_control',lambda *a:pytest.fail('disabled button dispatched'))
    assert attendance.handle_attendance(WIN,state)


def test_attendance_phase_survives_transport_and_geometry_but_binds_game_lifetime(current):
    row,_=current;fact=copy.deepcopy(row['fact']);key=attendance._phase_key(fact)
    fact['identity']=tuple(fact['identity'])
    fact['buttons'][repair_intro.ATTENDANCE_ADVANCE]['rect'][0]+=1
    assert attendance._phase_key(fact)==key
    fact['process_identity']['birth']+=1
    assert attendance._phase_key(fact)!=key
