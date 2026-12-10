import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import repair_intro,repair_ui,ui_stack,system_containers
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.life_execute import repair_dialog
from mm_assist.safety import autofarm_gates as gates
from test_repair_equipped_native import WIN


@pytest.fixture
def current(monkeypatch):
    sampled_at=time.perf_counter()
    monkeypatch.setattr(time,'perf_counter',lambda:sampled_at)
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/repair_intro_current_20261207.json').read_text('utf8'))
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


def native(row,**kwargs):
    return repair_ui.read_repair(1,row['ga'],row['rvas']['UIAPI'],1920,1440,budget_s=3,
        framework_rva=row['rvas']['FrameworkSingleton'],presentation_rva=row['rvas']['PresentationSingleton'],intro=True,**kwargs)


def test_current_repair_action_event_owner_raycast_and_geometry_replay(current):
    row,_=current
    fact=native(row)
    assert fact=={k:v for k,v in row['fact'].items() if k not in ('game_pid','process_identity')}
    assert fact['buttons'][repair_intro.ADVANCE]['usable']
    assert fact['buttons'][repair_intro.ADVANCE]['rect']==pytest.approx([0,0,1920,1440],abs=.0001)


def test_current_guarded_reader_and_default_reader_remain_distinct(current,monkeypatch):
    row,_=current;r=ui_stack.Il2CppUiStackReader();r._h=1;r._pid=16012;r._ga=row['ga']
    monkeypatch.setattr(r,'_ensure',lambda:True)
    monkeypatch.setattr(ui_stack,'read_identity',lambda *a:row['fact']['process_identity'])
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:16012)
    try:
        assert r.read_repair_intro_ui(1920,1440)==row['fact']
        assert not r.read_repair_ui(1920,1440)['present']
    finally:r._h=None


def test_dirty_current_shield_transform_rejected(current):
    row,put=current;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    shield=row['fact']['identity'][5];rect=o.link(shield,'Rect')
    put(o.ptr(rect+0x10)+0xf1,'<B',1)
    assert native(row) is None


def test_expired_snapshot_never_publishes_intro(current,monkeypatch):
    row,_=current
    monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    assert native(row) is None


@pytest.mark.parametrize('fault',['inactive','reload','quest','keywords','requested','playing','progress','play_type',
    'wrong_action','speaker','text','bubble','resize','writing','callback','multicast','raycast','graphic','disposed',
    'shield_inactive','covered','component_keywords','destroyed','source','target_system','invoker_owner','panel_binding'])
def test_unready_or_unbound_current_dialogue_never_authorizes_advance(current,fault):
    row,put=current;o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+3))
    _,_,component,ui,slot,shield,target=row['fact']['identity'];player,play,data,spot,go,action=row['fact']['model_identity']
    panel=o.link(ui,'panelControl');writer=o.link(panel,'typewriterEffect');graphic=row['fact']['buttons'][repair_intro.ADVANCE]['graphic']
    if fault in ('inactive','reload','quest','keywords','requested'):
        field={'inactive':'IsActive','reload':'IsReloading','quest':'IsTriggeredByQuestAcceptable','keywords':'HasKeywords','requested':'IsRequested'}[fault]
        put(o.field(player,'<'+field+'>k__BackingField'),'<?',fault!='inactive')
    elif fault in ('playing','progress','play_type'):
        field={'playing':'<DialoguePlayState>k__BackingField','progress':'keyframeProgressState','play_type':'<DialoguePlayType>k__BackingField'}[fault]
        put(o.field(player,field),'<i',1)
    elif fault=='wrong_action':put(o.field(play,'<DialogueAction>k__BackingField'),'<Q',ui)
    elif fault=='speaker':put(o.field(component,'currentSpeakerId'),'<i',0)
    elif fault=='text':put(o.field(panel,'currentText'),'<Q',0)
    elif fault=='bubble':put(o.field(panel,'bubbleState'),'<i',1)
    elif fault=='resize':put(o.field(panel,'resizeTweenReserved'),'<?',True)
    elif fault=='writing':put(o.field(writer,'waitTime'),'<f',.5)
    elif fault=='callback':put(repair_intro._inherited_field(o,action,'m_target'),'<Q',component)
    elif fault=='multicast':put(repair_intro._inherited_field(o,action,'delegates'),'<Q',ui)
    elif fault=='raycast':put(graphic+0x4a,'<?',False)
    elif fault=='graphic':put(graphic+0x60,'<Q',shield)
    elif fault=='disposed':put(o.field(o.link(target,'virtualObject'),'<IsDisposed>k__BackingField'),'<?',True)
    elif fault=='shield_inactive':put(o.ptr(shield+0x10)+0x39,'<?',False)
    elif fault in ('covered','component_keywords'):
        _,_,_,states=ui_stack._read_current_state_stacks(o.snapshot,row['ga'],row['rvas']['PresentationSingleton'])
        if fault=='covered':put(states['ReviveUIState'][0]+0x10,'<?',True)
        else:put(o.field(component,'isKeywordDisplaying'),'<?',True)
    elif fault=='destroyed':put(o.field(o.link(component,'uiResourceScope'),'isDestroyed'),'<?',True)
    elif fault=='source':put(o.field(component,'sourceGroup'),'<Q',ui)
    elif fault=='target_system':put(o.field(target,'<UISystem>k__BackingField'),'<Q',ui)
    elif fault=='invoker_owner':put(o.field(spot,'target'),'<Q',ui)
    elif fault=='panel_binding':put(o.field(slot,'<PanelSlot>k__BackingField'),'<Q',ui)
    assert native(row) is None


@pytest.fixture
def input_scene(monkeypatch):
    row=json.loads((Path(__file__).parent/'fixtures/prefab_controls/repair_intro_current_20261207.json').read_text('utf8'))
    s=SimpleNamespace(fact=row['fact'],clicks=[],cancelled=False,refused=False,fault='',reads=0)
    def stack(**kw):
        return ui_stack.UiStackSnap(ready=True,names=['HudUIStepState','DialogueInteractionUIState','DialogueHistoryButtonUIState'],
            sampled_ts=time.time(),process_identity=s.fact['process_identity'])
    def read(*a,**kw):
        s.reads+=1;fact=copy.deepcopy(s.fact)
        if s.fault=='changed' and s.reads%2==0:fact['identity'][1]+=16
        return fact
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:SimpleNamespace(read=stack,read_repair_intro_ui=read))
    monkeypatch.setattr(process,'pid_from_hwnd',lambda h:16012)
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:s.cancelled)
    def click(win,x,y,**kw):
        s.clicks.append((x,y))
        if s.fault=='exception':raise RuntimeError('unknown_after_down')
        return not s.refused
    monkeypatch.setattr(repair_dialog,'click_client',click)
    gates.reset_stage_gates_for_tests()
    yield s
    gates.reset_stage_gates_for_tests()


def test_intro_uses_bound_native_center_once_until_equipped_is_verified(input_scene):
    s=input_scene
    assert repair_dialog._click_repair_control(WIN,'repair_intro')==repair_intro.ADVANCE
    assert repair_dialog._click_repair_control(WIN,'repair_intro') is None
    assert s.clicks==[(960,720)]


@pytest.mark.parametrize('fault',['cancel','changed','refused','exception'])
def test_intro_cancellation_refusal_changed_identity_and_uncertain_dispatch(input_scene,fault):
    s=input_scene;s.fault=fault;s.cancelled=fault=='cancel';s.refused=fault=='refused'
    if fault=='exception':
        with pytest.raises(RuntimeError,match='unknown_after_down'):repair_dialog._click_repair_control(WIN,'repair_intro')
        assert repair_dialog._click_repair_control(WIN,'repair_intro') is None
    else:assert repair_dialog._click_repair_control(WIN,'repair_intro') is None
    assert len(s.clicks)==(1 if fault in ('refused','exception') else 0)


@pytest.mark.parametrize('equipped',[True,False])
def test_intro_waits_for_equipped_without_repeating_click(input_scene,monkeypatch,equipped):
    s=input_scene;out={};monkeypatch.setattr(repair_dialog,'_wait_repair_equipped',lambda win:equipped)
    assert repair_dialog._advance_repair_intro(WIN,out) is equipped
    assert out['advanced']==repair_intro.ADVANCE and s.clicks==[(960,720)]
    if not equipped:
        assert out['waiting_native'] and out['stage']=='equipped'
        assert not repair_dialog._advance_repair_intro(WIN,{})
        assert len(s.clicks)==1


@pytest.mark.parametrize('appears,accepted', [(True,True),(True,False),(False,True)])
def test_late_intro_is_checked_inside_existing_equipped_wait(monkeypatch,appears,accepted):
    state=SimpleNamespace(now=0.,clicked=False,calls=[])
    monkeypatch.setattr(repair_dialog.time,'monotonic',lambda:state.now)
    monkeypatch.setattr(repair_dialog.time,'sleep',lambda n:setattr(state,'now',state.now+n))
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:False)
    def view(win,profile='repair_all'):
        if profile=='repair_intro':return {} if appears and state.now>=.6 else None
        return {} if state.clicked and accepted and state.now>=.9 else None
    def click(win,profile):
        state.calls.append(profile);state.clicked=True
        return repair_intro.ADVANCE if accepted else None
    monkeypatch.setattr(repair_dialog,'_repair_control_view',view)
    monkeypatch.setattr(repair_dialog,'_click_repair_control',click)
    assert repair_dialog._wait_repair_equipped(WIN,advance_intro=True) is (appears and accepted)
    assert state.calls==(['repair_intro'] if appears else [])
    assert state.now<=3.01


def test_equipped_wait_cancellation_never_advances_late_intro(monkeypatch):
    monkeypatch.setattr(repair_dialog,'op_cancelled',lambda:True)
    monkeypatch.setattr(repair_dialog,'_click_repair_control',lambda *a:pytest.fail('cancelled'))
    assert not repair_dialog._wait_repair_equipped(WIN,advance_intro=True)

@pytest.mark.parametrize('initial',['intro','keyword'])
def test_chain_resumes_current_intro_or_advances_after_keyword_once(input_scene,monkeypatch,initial):
    import numpy as np
    state={'page':initial,'equipped':0};frame=np.zeros((1440,1920,3),dtype=np.uint8)
    def view(win,profile='repair_all'):
        if profile=='repair_intro' and state['page']=='intro':return input_scene.fact
        if profile=='repair_all' and state['page']=='equipped':return {}
        return None
    monkeypatch.setattr(repair_dialog,'_repair_control_view',view)
    monkeypatch.setattr(repair_dialog,'_peek_dialog_active',lambda:True)
    monkeypatch.setattr(repair_dialog,'_snap_frame',lambda *a:(WIN,frame,[]))
    monkeypatch.setattr(repair_dialog,'_repair_keyword_hit',lambda *a,**kw:object() if state['page']=='keyword' else None)
    monkeypatch.setattr(repair_dialog,'_wait_repair_entry',lambda *a:(10,20,'修理') if state['page']=='keyword' else pytest.fail('must not repeat keyword on intro'))
    monkeypatch.setattr(repair_dialog.time,'sleep',lambda *a:None)
    monkeypatch.setattr('mm_assist.platform.window.focus_window',lambda *a,**kw:None)
    def click(win,x,y,**kw):
        input_scene.clicks.append((x,y));state['page']='intro' if state['page']=='keyword' else 'equipped';return True
    monkeypatch.setattr(repair_dialog,'click_client',click)
    def equipped(*a,**kw):
        assert state['page']=='equipped';state['equipped']+=1;return '全部修理'
    monkeypatch.setattr(repair_dialog,'click_full_repair_button',equipped)
    monkeypatch.setattr(repair_dialog,'click_confirm_repair',lambda *a,**kw:None)
    _,out=repair_dialog._repair_dialog_chain_once(None,WIN,lines=[],img=frame)
    assert out['advanced']==repair_intro.ADVANCE and not out['ok']
    assert state['equipped']==1 and input_scene.clicks==([(10,20)] if initial=='keyword' else [])+[(960,720)]


@pytest.mark.parametrize('duplicate',['state','component'])
def test_duplicate_current_owner_rejected(current,monkeypatch,duplicate):
    row,_=current
    if duplicate=='state':
        original=ui_stack._read_current_state_stacks
        def stacks(*a,**kw):
            layers,names,category,states=original(*a,**kw);states['DialogueInteractionUIState']*=2
            return layers,names,category,states
        monkeypatch.setattr(ui_stack,'_read_current_state_stacks',stacks)
    else:
        original=repair_intro.current_entity_components
        def components(*a,**kw):
            values,details=original(*a,**kw);values['DialogueInteractionUIComponent']*=2;return values,details
        monkeypatch.setattr(repair_intro,'current_entity_components',components)
    assert native(row) is None
