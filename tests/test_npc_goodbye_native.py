import time
import copy
from types import SimpleNamespace as NS

import numpy as np

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import repair_intro,repair_ui,ui_stack,button_hits
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.life_execute import repair_dialog
from test_repair_intro_native import current
from test_repair_equipped_native import WIN


def declare_end_action(row, put):
    o = _Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    player,play,*_ = row['fact']['model_identity']
    action = o.link(play,'<DialogueAction>k__BackingField')
    klass = o.ptr(action)
    table, label, static = 0x71000000, 0x71001000, 0x71002000
    put(o.ptr(klass+0x10),'<160s',b'EndDialogueDialogueActionData\0')
    put(klass+0x120,'<H',1)
    put(klass+0x80,'<Q',table)
    put(klass+0xb8,'<Q',static)
    put(table,'<QQQiI',label,0,klass,0,0)
    put(label,'<160s',b'Instance\0')
    put(static,'<Q',action)
    return action,klass,table,label,static


def read(row, **options):
    return repair_ui.read_repair(1,row['ga'],row['rvas']['UIAPI'],1920,1440,budget_s=3,
        framework_rva=row['rvas']['FrameworkSingleton'],presentation_rva=row['rvas']['PresentationSingleton'],
        intro=True,goodbye=True,**options)


def test_declared_end_singleton_uses_recorded_dialogue_shield_geometry(current):
    row, put = current
    declare_end_action(row,put)
    fact = read(row)
    assert fact['profile']=='npc_goodbye' and fact['owner_kind']=='current_npc_goodbye_dialogue'
    assert fact['identity']==row['fact']['identity'] and fact['model_identity']==row['fact']['model_identity']
    assert fact['dialogue_text']==row['fact']['dialogue_text']
    assert fact['buttons']=={repair_intro.GOODBYE:row['fact']['buttons'][repair_intro.ADVANCE]}
    assert fact['buttons'][repair_intro.GOODBYE]['rect']==pytest.approx([0,0,1920,1440],abs=.0001)


def test_repair_action_and_attendance_mode_cannot_be_goodbye(current):
    row,put = current
    assert read(row) is None
    declare_end_action(row,put)
    o = _Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    player,play,data,*_ = row['fact']['model_identity']
    put(o.field(player,'<DialoguePlayType>k__BackingField'),'<i',3)
    put(o.field(data,'DialoguePlayType'),'<i',3)
    assert read(row,attendance_intro=True) is None
    assert repair_ui.read_repair(1,row['ga'],row['rvas']['UIAPI'],1920,1440,budget_s=3,
        framework_rva=row['rvas']['FrameworkSingleton'],presentation_rva=row['rvas']['PresentationSingleton'],intro=True) is None


@pytest.mark.parametrize('fault',['singleton','static','field_name','field_offset','owner','extra_field',
    'play_type','playing','keywords','writing','text','speaker','raycast','covered','snapshot'])
def test_changed_end_data_or_unready_dialogue_never_publishes_goodbye(current,monkeypatch,fault):
    row,put = current
    action,klass,table,label,static = declare_end_action(row,put)
    o = _Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    _,_,component,ui,slot,shield,target = row['fact']['identity']
    player,play,data,*_ = row['fact']['model_identity']
    panel = o.link(ui,'panelControl')
    graphic = row['fact']['buttons'][repair_intro.ADVANCE]['graphic']
    if fault=='singleton':put(static,'<Q',0)
    elif fault=='static':put(klass+0xb8,'<Q',0)
    elif fault=='field_name':put(label,'<160s',b'Unrelated\0')
    elif fault=='field_offset':put(table+24,'<i',16)
    elif fault=='owner':put(table+16,'<Q',0)
    elif fault=='extra_field':put(klass+0x120,'<H',2)
    elif fault=='play_type':put(o.field(player,'<DialoguePlayType>k__BackingField'),'<i',3)
    elif fault=='playing':put(o.field(player,'<DialoguePlayState>k__BackingField'),'<i',1)
    elif fault=='keywords':put(o.field(component,'isKeywordDisplaying'),'<?',True)
    elif fault=='writing':put(o.field(o.link(panel,'typewriterEffect'),'waitTime'),'<f',1.)
    elif fault=='text':put(o.field(panel,'currentText'),'<Q',0)
    elif fault=='speaker':put(o.field(component,'currentSpeakerId'),'<i',0)
    elif fault=='raycast':put(graphic+button_hits.load_config()['offsets']['Graphic.m_RaycastTarget'],'<?',False)
    elif fault=='covered':
        original = ui_stack._read_current_state_stacks
        def covered(*args,**kwargs):
            stacks,names,category,states = original(*args,**kwargs)
            return stacks,[*names,'UnknownPopupUIState'],category,states
        monkeypatch.setattr(ui_stack,'_read_current_state_stacks',covered)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    assert read(row) is None


def test_new_shared_reader_keeps_process_and_geometry_guards(current,monkeypatch):
    row,put = current
    declare_end_action(row,put)
    reader = ui_stack.Il2CppUiStackReader()
    reader._h=1;reader._pid=16012;reader._ga=row['ga']
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:row['fact']['process_identity'])
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:16012)
    try:
        fact = reader.read_npc_goodbye_ui(1920,1440)
        assert fact['profile']=='npc_goodbye' and fact['process_identity']==row['fact']['process_identity']
        assert reader.read_repair_ui(1920,1440)['present'] is False
    finally:
        reader._h=None


def test_explicit_guarded_control_view_consumes_the_paired_native_reader(current,monkeypatch):
    row,put = current
    declare_end_action(row,put)
    reader = ui_stack.Il2CppUiStackReader()
    reader._h=1;reader._pid=16012;reader._ga=row['ga']
    identity = row['fact']['process_identity']
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:16012)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    monkeypatch.setattr(process,'pid_from_hwnd',lambda *a:16012)
    monkeypatch.setattr(reader,'read',lambda **kw:ui_stack.UiStackSnap(
        names=['HudUIStepState','DialogueInteractionUIState','TutorialTooltipUIState'],
        ready=True,sampled_ts=time.time(),process_identity=identity))
    try:
        fact = repair_dialog._repair_control_view(WIN,'npc_goodbye')
        assert fact and fact['profile']=='npc_goodbye'
        assert fact['buttons'][repair_intro.GOODBYE]['usable']
    finally:
        reader._h=None


@pytest.fixture
def consumer(current, monkeypatch):
    row, put = current
    declare_end_action(row, put)
    reader = ui_stack.Il2CppUiStackReader()
    reader._h=1;reader._pid=16012;reader._ga=row['ga']
    identity = row['fact']['process_identity']
    state = NS(row=row, put=put, reader=reader, fault='', calls=0, window=copy.copy(WIN))
    monkeypatch.setattr(ui_stack, 'read_identity', lambda *a: identity)
    monkeypatch.setattr(ui_stack, 'find_game_pid', lambda: 16012)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    monkeypatch.setattr(process, 'pid_from_hwnd', lambda *a: 99 if state.fault=='window_pid' else 16012)
    def stack(**kwargs):
        state.calls += 1
        names=['HudUIStepState','DialogueInteractionUIState','DialogueHistoryButtonUIState','TutorialTooltipUIState']
        if state.fault=='covered' or state.fault=='stack_changed' and state.calls%2==0:names.append('UnknownPopupUIState')
        return ui_stack.UiStackSnap(names=names,ready=state.fault!='unready',
            error='busy' if state.fault=='stack_error' else '',
            sampled_ts=time.time()+(-10 if state.fault=='stale' else 10 if state.fault=='future' else 0),
            process_identity={} if state.fault=='process' else identity)
    monkeypatch.setattr(reader, 'read', stack)
    monkeypatch.setattr(repair_dialog, 'refresh_window', lambda win: win)
    monkeypatch.setattr('mm_assist.perception.game_frame.get_frame', lambda: NS(to_window=lambda: state.window))
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a,**kw: pytest.fail('image recognition'))
    yield state
    reader._h=None


@pytest.mark.parametrize('pixels', [None, 0, 255])
def test_consumer_uses_current_declared_end_shield_with_any_pixels_or_no_frame(consumer, pixels):
    frame=None if pixels is None else np.full((1440,1920,3),pixels,np.uint8)
    assert repair_dialog.locate_npc_goodbye_click(frame)==(960,720)
    assert consumer.calls==2


@pytest.mark.parametrize('fault', ['unready','covered','stack_changed','stack_error','stale','future','window_pid','process'])
def test_consumer_rejects_native_binding_fault_before_returning_point(consumer, fault):
    consumer.fault=fault
    assert repair_dialog.locate_npc_goodbye_click() is None
    assert consumer.calls == (1 if fault in ('unready', 'covered', 'stack_error') else 2)


def test_consumer_uses_current_shield_rectangle_instead_of_historical_center(consumer, monkeypatch):
    from mm_assist.memory.readers import repair_intro as module
    monkeypatch.setattr(module, 'overlay_rect', lambda *a,**kw: [100,200,300,400])
    assert repair_dialog.locate_npc_goodbye_click()==(250,400)


@pytest.mark.parametrize('size', [(1280,960),(1920,1431),(960,720)])
def test_consumer_rejects_client_sizes_that_disagree_with_recorded_unity_geometry(consumer, size):
    win=NS(hwnd=WIN.hwnd,width=size[0],height=size[1])
    assert repair_dialog.locate_npc_goodbye_click(win=win) is None


@pytest.mark.parametrize('frame', [object(), np.zeros((100,100,3),np.uint8)])
def test_consumer_rejects_incompatible_supplied_frame_before_read(consumer, frame):
    assert repair_dialog.locate_npc_goodbye_click(frame) is None
    assert consumer.calls==0


def test_consumer_without_explicit_or_bound_window_is_unknown(consumer, monkeypatch):
    monkeypatch.setattr('mm_assist.perception.game_frame.get_frame', lambda: None)
    assert repair_dialog.locate_npc_goodbye_click() is None
    assert consumer.calls==0


def test_consumer_uses_foreground_scope_window(consumer, monkeypatch):
    from mm_assist.safety.input import _FOREGROUND_INPUT_WINDOW
    monkeypatch.setattr('mm_assist.perception.game_frame.get_frame', lambda: pytest.fail('scope already bound'))
    token=_FOREGROUND_INPUT_WINDOW.set(consumer.window)
    try:assert repair_dialog.locate_npc_goodbye_click()==(960,720)
    finally:_FOREGROUND_INPUT_WINDOW.reset(token)


def test_consumer_rejects_window_size_change_during_read(consumer, monkeypatch):
    calls=[]
    def refresh(win):
        calls.append(win)
        return win if len(calls)==1 else NS(hwnd=win.hwnd,width=1280,height=960)
    monkeypatch.setattr(repair_dialog, 'refresh_window', refresh)
    assert repair_dialog.locate_npc_goodbye_click() is None


@pytest.mark.parametrize('fault', ['singleton','repair_action','keywords','writing','raycast'])
def test_consumer_rejects_unready_or_unrelated_end_action_through_real_reader(consumer, fault):
    row,put=consumer.row,consumer.put
    o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    player,play,*_=row['fact']['model_identity']
    _,_,component,ui,*_=row['fact']['identity']
    action=o.link(play,'<DialogueAction>k__BackingField')
    if fault=='singleton':put(o.ptr(o.ptr(action)+0xb8),'<Q',0)
    elif fault=='repair_action':put(o.ptr(o.ptr(action)+0x10),'<160s',b'OpenNPCRepairDialogueActionData\0')
    elif fault=='keywords':put(o.field(component,'isKeywordDisplaying'),'<?',True)
    elif fault=='writing':
        writer=o.link(o.link(ui,'panelControl'),'typewriterEffect')
        put(o.field(writer,'waitTime'),'<f',1.)
    else:
        graphic=row['fact']['buttons'][repair_intro.ADVANCE]['graphic']
        put(graphic+button_hits.load_config()['offsets']['Graphic.m_RaycastTarget'],'<?',False)
    assert repair_dialog.locate_npc_goodbye_click() is None
