import importlib
import copy
import json
from types import SimpleNamespace

from native_geometry import recorded_geometry
import pytest

from mm_assist.config import ROOT
from mm_assist.life_plan import controller, execution_records
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.life_plan.types import LifeSnapshot, PlanItem, ExecuteResult




@pytest.fixture
def scene(monkeypatch,tmp_path):
    m=importlib.import_module('mm_assist.life_plan.game_stop')
    monkeypatch.setattr(m,'_capture_evidence',lambda *_: (_ for _ in ()).throw(OSError('offline evidence')))
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **kw: pytest.fail('network regression requested image matching'))
    controller.reset_controller_for_tests()
    item=PlanItem('p1','feed','投料 布料')
    monkeypatch.setattr(controller,'plan_life',lambda *a,**k:[item])
    controller.start_life(snapshot=LifeSnapshot(ok=True),now=1000)
    monkeypatch.setattr(execution_records,'_RECORDER',execution_records.ExecutionRecorder(tmp_path/'records.json'))
    from mm_assist.safety import autofarm_gates
    autofarm_gates.reset_stage_gates_for_tests()
    clock=[0.]
    monkeypatch.setattr(m.time,'monotonic',lambda:clock[0])
    monkeypatch.setattr(m.time,'sleep',lambda dt:clock.__setitem__(0,clock[0]+dt))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons',lambda:None)
    from mm_assist.perception.network_retry import observe_network_retry
    native=json.loads((ROOT/"tests/fixtures/prefab_controls/network_retry_20261206.json").read_text("utf8"))["fact"]
    network=[copy.deepcopy(native)]
    monkeypatch.setattr("mm_assist.memory.readers.ui_stack.shared_ui_stack_reader",
                        lambda:SimpleNamespace(read_network_ui=lambda *a,**k:copy.deepcopy(network[0])))
    monkeypatch.setattr(m,"_network_retry_point",observe_network_retry)
    frame=ClientGeometry((552,736))
    clear=ClientGeometry((552,736))
    clicks=[]
    def capture(*_):
        network[0]={**native,'present':not bool(clicks)}
        return clear if clicks else frame
    monkeypatch.setattr(m,'_capture',capture)
    def click(win,x,y,**kw):
        assert not m.game_stop_interrupted(force=True)
        clicks.append((clock[0],x,y,kw['method']))
        return True
    monkeypatch.setattr('mm_assist.safety.input.click_client',click)
    yield SimpleNamespace(m=m,clock=clock,clicks=clicks,frame=frame,clear=clear,item=item,
        win=SimpleNamespace(hwnd=123,width=736,height=552),network=network,native=native)
    controller.reset_controller_for_tests()
    autofarm_gates.reset_stage_gates_for_tests()


def run(scene):
    calls=[]
    @scene.m.guard_life_pump
    def work(*_): calls.append('business')
    work(None,scene.win)
    return calls


@pytest.mark.parametrize('tracking',[False,True])
def test_wait_five_click_once_then_new_pump_rechecks_without_replaying_pending(scene,tracking):
    controller._STATE.pause_on_failure=tracking
    controller.wait_action_completion('p1',1000,ExecuteResult(False,'action_pending',action_issued=True))
    pending=controller.get_controller().pending_action
    assert run(scene)==[]
    assert len(scene.clicks)==1 and scene.clicks[0][:3]==pytest.approx((5.,433,497))
    assert controller.get_controller().pending_action==pending
    assert not controller.get_controller().paused
    assert run(scene)==['business']


@pytest.mark.parametrize('event',['pause','new_start','f8','lease'])
def test_cancellation_during_hold_never_clicks_or_overwrites_new_state(scene,monkeypatch,event):
    from mm_assist.safety import lease
    if event=='lease':
        monkeypatch.setattr(lease,'in_test_mode',lambda:True)
        monkeypatch.setattr(lease,'current_lease',lambda:SimpleNamespace(alive=lambda:scene.clock[0]<1))
    def sleep(dt):
        scene.clock[0]+=dt
        if scene.clock[0]>=1:
            if event=='pause': controller.pause_life()
            elif event=='new_start': controller.start_life(snapshot=LifeSnapshot(ok=True),now=2000)
            elif event=='f8': lease._cancel_event.set()
    monkeypatch.setattr(scene.m.time,'sleep',sleep)
    assert run(scene)==[] and scene.clicks==[]
    if event=='new_start': assert controller.get_controller().life_started_at==2000


@pytest.mark.parametrize('change',['clear','missing_native','unknown_stop','fatal','exception'])
def test_changed_or_unavailable_frame_before_dispatch_never_clicks(scene,monkeypatch,change):
    from synthetic_stop_facts import stop_fact
    def observe():
        if change=='unknown_stop' and 5<=scene.clock[0]<10:raise scene.m.FrameUnavailable('native stop facts unavailable')
        return stop_fact(*(('runtime','disconnect') if change=='fatal' and scene.clock[0]>=5 else ()))
    monkeypatch.setattr(scene.m,'_native_stop_fact',observe)
    def capture(*_):
        if scene.clock[0]<5: return scene.frame
        if scene.clock[0]>=10 and change in {'missing_native','exception','unknown_stop'}:
            scene.network[0]={**scene.native,'present':False}
            return scene.clear
        if change=='exception': raise OSError('render failed')
        if change=='missing_native':
            scene.network[0]=None
            return scene.frame
        if change=='clear':
            scene.network[0]={**scene.native,'present':False}
            return scene.clear
        if change=='unknown_stop': return scene.frame
        return recorded_geometry(ROOT/'tests/fixtures/game_stop/both_1920.png')
    monkeypatch.setattr(scene.m,'_capture',capture)
    assert run(scene)==[] and scene.clicks==[]


def test_unresponsive_button_keeps_retrying_every_five_seconds_without_pause(scene,monkeypatch):
    def capture(*_):
        scene.network[0]={**scene.native,'present':len(scene.clicks)<3}
        return scene.clear if len(scene.clicks)>=3 else scene.frame
    monkeypatch.setattr(scene.m,'_capture',capture)
    assert run(scene)==[]
    assert [c[0] for c in scene.clicks]==pytest.approx([5.,10.,15.])
    assert not controller.get_controller().paused
    assert controller.get_controller().queue==[scene.item]


def test_input_refusal_waits_for_new_evidence_without_pausing(scene,monkeypatch):
    from mm_assist.safety import input as inputs
    calls=[]
    def refuse(*a,**kw):
        calls.append(scene.clock[0])
        if len(calls)==1: raise RuntimeError('click_ui_not_ready: target changed')
        scene.clicks.append((scene.clock[0],a[1],a[2],kw['method']))
        return True
    monkeypatch.setattr(inputs,'click_client',refuse)
    assert run(scene)==[]
    assert calls==pytest.approx([5.,10.])
    assert not controller.get_controller().paused


def test_real_native_input_guard_rechecks_retry_fact_and_ready_stack(scene,monkeypatch):
    from mm_assist.safety import input as inputs,lease
    from mm_assist.memory.readers import ui_stack
    checks=[]
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:SimpleNamespace(read=lambda **kw:
        checks.append(kw) or SimpleNamespace(ready=True,sampled_ts=scene.m.time.time(),names=['HudUIStepState']),
        read_network_ui=lambda *a,**k:copy.deepcopy(scene.network[0])))
    monkeypatch.setattr('mm_assist.jobs.bar.click_owner_block_reason',lambda:'')
    monkeypatch.setattr(lease,'require_action',lambda *a,**kw:checks.append(kw))
    def click(win,x,y,**kw):
        inputs._guard_before_input('click',win,method=kw['method'],client_xy=(x,y))
        scene.clicks.append((scene.clock[0],x,y,kw['method']))
        return True
    monkeypatch.setattr(inputs,'click_client',click)
    assert run(scene)==[] and len(scene.clicks)==1
    assert {'force':True} in checks
    assert not controller.get_controller().paused


@pytest.mark.parametrize('already_production', [False, True])
@pytest.mark.parametrize('refused', [False, True])
def test_retry_owns_only_missing_production_scope_and_restores_it(scene, monkeypatch,
        already_production, refused):
    from mm_assist.safety import input as inputs, lease
    from mm_assist.safety.readonly import deny_input
    lease.production_mode(already_production)
    def click(win, x, y, **kwargs):
        assert lease.in_production_mode()
        deny_input('click_client')
        lease.require_action('click', win.hwnd, require_foreground=False, method='unit')
        scene.clicks.append((scene.clock[0], x, y, kwargs['method']))
        if refused:
            raise RuntimeError('click_ui_not_ready')
        return True
    monkeypatch.setattr(inputs, 'click_client', click)
    assert run(scene) == []
    assert len(scene.clicks) == 1
    assert lease.in_production_mode() is already_production


def test_retry_does_not_enable_production_inside_test_lease(scene, monkeypatch):
    from mm_assist.safety import input as inputs, lease
    lease.enter_test_mode()
    monkeypatch.setattr(lease, 'current_lease', lambda: SimpleNamespace(alive=lambda: True))
    def click(win, x, y, **kwargs):
        assert lease.in_test_mode() and not lease.in_production_mode()
        scene.clicks.append((scene.clock[0], x, y, kwargs['method']))
        return True
    monkeypatch.setattr(inputs, 'click_client', click)
    assert run(scene) == []
    assert len(scene.clicks) == 1 and not lease.in_production_mode()


@pytest.mark.parametrize('nested_confirm', [False, True])
def test_retry_native_button_owns_modal_shield_only_during_dispatch(scene, monkeypatch, nested_confirm):
    from contextlib import nullcontext
    from mm_assist.safety import input as inputs, lease
    from mm_assist.memory.readers import ui_stack
    names = ['HudUIStepState', 'CraftingHubUIState', 'ButtonCommonPopupUIState',
        'TutorialTooltipUIState', 'ClickShieldUIState', 'CraftingHubPopupUIInstance',
        'AlteringFacilityPopupUIInstance', 'AlteringPanelPopupUIInstance', 'ButtonCommonPopupInstance']
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: SimpleNamespace(
        read=lambda **kw: ui_stack.UiStackSnap(ready=True, sampled_ts=scene.m.time.time(), names=names),
        read_network_ui=lambda *a, **kw: copy.deepcopy(scene.network[0])))
    monkeypatch.setattr('mm_assist.jobs.bar.click_owner_block_reason', lambda: '')
    monkeypatch.setattr(lease, 'require_action', lambda *a, **kw: None)
    def click(win, x, y, **kwargs):
        for kind in ('drag', 'key'):
            with pytest.raises(RuntimeError, match='click_ui_blocked'):
                inputs._guard_before_input(kind, win, method=kwargs['method'], client_xy=(x, y))
        try:
            inputs._guard_before_input('click', win, method=kwargs['method'], client_xy=(x, y))
        except RuntimeError as exc:
            pytest.fail(str(exc))
        scene.clicks.append((scene.clock[0], x, y, kwargs['method']))
        return True
    monkeypatch.setattr(inputs, 'click_client', click)
    with inputs.facility_confirm_input_scope((10, 20), (736, 552)) if nested_confirm else nullcontext():
        assert run(scene) == []
    assert len(scene.clicks) == 1
    with pytest.raises(RuntimeError, match='click_ui_blocked'):
        inputs._guard_before_input('click', scene.win, method='sendinput', client_xy=(433, 497))


@pytest.mark.parametrize('change', ['valid', 'no_scope', 'no_target', 'inactive', 'point', 'window',
    'old_native', 'future_native', 'old_stack', 'future_stack', 'no_state', 'no_instance',
    'duplicate_popup', 'state_order', 'new_modal', 'shield_above', 'other_blocker'])
def test_retry_shield_exception_requires_current_bound_topmost_popup(scene, change):
    scene.clock[0] = 10
    names = ['HudUIStepState', 'ButtonCommonPopupUIState', 'ClickShieldUIState',
        'CraftingHubPopupUIInstance', 'ButtonCommonPopupInstance']
    watch = SimpleNamespace(active=lambda: change != 'inactive', win=scene.win,
        retry_point=None if change == 'no_target' else (433, 497), checked=10.)
    point, hwnd, sampled = (433, 497), scene.win.hwnd, scene.m.time.time()
    if change == 'point': point = (434, 497)
    if change == 'window': hwnd += 1
    if change == 'old_native': watch.checked -= 2.01
    if change == 'future_native': watch.checked += 1
    if change == 'old_stack': sampled -= 2.01
    if change == 'future_stack': sampled += 1
    if change == 'no_state': names.remove('ButtonCommonPopupUIState')
    if change == 'no_instance': names.remove('ButtonCommonPopupInstance')
    if change == 'duplicate_popup': names.append('ButtonCommonPopupInstance')
    if change == 'state_order': names = ['ButtonCommonPopupInstance', 'ButtonCommonPopupUIState']
    if change == 'new_modal': names.append('UnexpectedPopupUIInstance')
    if change == 'shield_above': names.append('ClickShieldInstance')
    if change == 'other_blocker': names.append('ToyTransparentLayerUIState')
    token = scene.m._WATCH.set(None if change == 'no_scope' else watch)
    try:
        assert scene.m.network_retry_input_stack_current(names, point, hwnd, sampled) is (change == 'valid')
    finally:
        scene.m._WATCH.reset(token)


def test_fatal_during_retry_keeps_exact_fatal_frame_and_original_pause_rule(scene,monkeypatch):
    from synthetic_stop_facts import install_stops
    install_stops(monkeypatch,scene.m,lambda:('runtime','disconnect') if scene.clock[0]>=5 else ())
    fatal=recorded_geometry(ROOT/'tests/fixtures/game_stop/both_1920.png')
    saved=[]
    monkeypatch.setattr(scene.m,'_capture',lambda *_:scene.frame if scene.clock[0]<5 else fatal)
    monkeypatch.setattr(scene.m.GameStopWatch,'_evidence',lambda self,frame,*args:saved.append(frame))
    assert run(scene)==[] and scene.clicks==[]
    assert controller.get_controller().paused
    assert '連線已中斷' in controller.get_controller().current_action
    assert len(saved)==1 and saved[0] is fatal
