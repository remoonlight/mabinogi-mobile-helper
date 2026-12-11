from copy import deepcopy
import json
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace

import pytest

from mm_assist.life_plan import controller, fishing_runtime as runtime
from mm_assist.life_plan.tasks import LifeTask
from mm_assist.life_plan.types import LifeSnapshot
from mm_assist.memory.readers.fishing import METADATA_SHA256


def fact(stamp=100., *, phase=5, button=6, auto=False, inventory=None):
    hit = {'present': True, 'usable': True, 'rect': [800, 600, 80, 80], 'identity': [101, 102]}
    return {'profile': 'fishing', 'game_pid': 10, 'sampled_ts': stamp, 'channel_id': 99,
        'process_identity': {'pid': 10, 'birth': 20, 'module_base': 30, 'verified': True,
            'config_sha256': 'config', 'files': {'global-metadata.dat': METADATA_SHA256}},
        'identity': [1, 2, 3, 4, 5, 6, 7], 'screen_size': [960, 720], 'hud_idle_page': True,
        'data': {'phase_raw': phase, 'fishery_id': 80 if phase in (1, 2) else 0,
            'selected_bait': 0, 'gauge': 70., 'max_gauge': 100., 'cooldown': 0.,
            'builtin_auto': auto, 'chance_at': 10., 'phase_serial': 3, 'button_state_raw': button, 'available': True},
        'inventory': inventory if inventory is not None else {'鱼': 1}, 'bait_count': 0,
        'buttons': {'cast' if button == 6 else 'pull': hit} if button in (6, 7) else {}, 'popup': None}


@pytest.fixture
def session(monkeypatch):
    clock = [100.]
    monkeypatch.setattr(runtime.time, 'time', lambda: clock[0])
    monkeypatch.setattr('mm_assist.life_plan.execution_records._get', lambda: None)
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted', lambda: False)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    monkeypatch.setattr('mm_assist.platform.window.is_foreground', lambda hwnd: True)
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',
                        lambda: SimpleNamespace(fresh=True, stp=0, timestamp=clock[0]))
    reader = SimpleNamespace(current=fact(button=4))
    def read(*args, inventory=False, **kwargs):
        row = deepcopy(reader.current)
        if row is not None:
            row['sampled_ts'] = clock[0]
            if not inventory:
                row['inventory'] = None
        return row
    reader.read_fishing_state = read
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader', lambda: reader)
    actions, navigations, walks = [], [], []
    monkeypatch.setattr(runtime, '_dispatch', lambda reader, win, view, action, **kw: actions.append(action) or True)
    seek_native=runtime._seek_cast_with_drag
    reader.seek_result=None
    def seek(*a,**k):
        walks.append(True)
        if reader.seek_result is not None:
            reader.current=deepcopy(reader.seek_result)
            return reader.current
        return None
    monkeypatch.setattr(runtime,'_seek_cast_with_drag',seek)
    controller.reset_controller_for_tests()
    controller.start_life(task=LifeTask('fishing', rounds=1), snapshot=LifeSnapshot(True), now=1)
    win = SimpleNamespace(hwnd=11, width=960, height=720)
    def tick(row=None):
        clock[0] += .1
        if row is not None:reader.current = row
        runtime.pump_fishing_once(None, win)
        return controller.get_controller()
    def prepare_rod():
        reader.current = fact()
        return controller.get_controller()
    yield SimpleNamespace(clock=clock, reader=reader, actions=actions, navigations=navigations, walks=walks, seek_native=seek_native, tick=tick, prepare_rod=prepare_rod, win=win)
    controller.reset_controller_for_tests()


def test_native_frames_reject_old_owner_build_and_stale_sample_without_treating_default_bait_as_empty():
    view = fact()
    frame = runtime.frame_from_fact(view, now=100)
    assert frame.bait_count == 1 and frame.inventory_ready and frame.cast_prompt
    view['data']['max_gauge'] = 0
    assert runtime.frame_from_fact(view, now=100).valid(100)
    with pytest.raises(ValueError):runtime.frame_from_fact(view, now=101)
    view['process_identity']['files']['global-metadata.dat'] = 'other'
    with pytest.raises(ValueError):runtime.frame_from_fact(view, now=100)
    view = fact()
    view['identity'][5] = 0
    with pytest.raises(ValueError):runtime.frame_from_fact(view, now=100)


def test_full_loop_casts_once_hooks_immediately_and_verifies_loot(session):
    state = session.prepare_rod()
    assert not session.navigations and not session.actions
    assert not session.actions
    session.tick()
    assert session.actions == ['cast']
    session.tick()
    assert session.actions == ['cast']
    session.tick(fact(phase=1, button=1))
    state = session.tick(fact(phase=2, button=7))
    assert session.actions == ['cast', 'pull'] and state.fishing.pending == 'pull'
    session.tick()
    assert session.actions == ['cast', 'pull']
    state = session.tick(fact(phase=3, button=6, inventory={'鱼': 3}))
    assert not state.running and state.task_completed == 1
    assert state.fishing.caught == {'鱼': 2} and state.fishing.occurrences == {'鱼': 1}
    assert not state.queue and not state.current


def test_success_without_received_loot_waits_and_never_recasts(session):
    session.prepare_rod()
    session.tick()
    session.tick(fact(phase=1, button=1))
    session.tick(fact(phase=2, button=7))
    state = session.tick(fact(phase=3, button=6))
    assert state.running and not state.task_completed and session.actions == ['cast', 'pull']
    session.clock[0] += 9
    state = session.tick()
    assert not state.running and '未核对到账' in state.current_action
    assert session.actions == ['cast', 'pull']


@pytest.mark.parametrize('phase',[0,1,2,3])
def test_hook_then_cast_icon_recasts_immediately_and_verifies_previous_loot_later(session,phase):
    controller.reset_controller_for_tests()
    controller.start_life(task=LifeTask('fishing'),snapshot=LifeSnapshot(True),now=1)
    session.tick(fact())
    session.tick(fact(phase=1,button=1))
    session.tick(fact(phase=2,button=7))
    assert session.actions==['cast','pull']
    row=fact(phase=phase,button=6)
    state=session.tick(row)
    assert session.actions==['cast','pull','cast'] and not session.navigations
    assert state.fishing.pending=='cast' and len(state.fishing.awaiting_loot)==1
    assert state.fishing.completed==0 and not state.fishing.caught
    session.tick(row)
    assert session.actions==['cast','pull','cast']
    state=session.tick(fact(phase=1,button=1,inventory={'鱼':2}))
    assert state.fishing.completed==1 and state.fishing.caught=={'鱼':1}
    assert not state.fishing.awaiting_loot and state.fishing.active_round
    session.tick(fact(phase=2,button=7,inventory={'鱼':2}))
    state=session.tick(fact(phase=3,button=6,inventory={'鱼':3}))
    assert state.fishing.completed==2 and state.fishing.caught=={'鱼':2}
    assert session.actions==['cast','pull','cast','pull','cast']


def test_deferred_receipt_is_not_counted_twice_and_stops_if_inventory_never_changes(session):
    controller.reset_controller_for_tests()
    controller.start_life(task=LifeTask('fishing'),snapshot=LifeSnapshot(True),now=1)
    session.tick(fact())
    session.tick(fact(phase=1,button=1))
    session.tick(fact(phase=2,button=7))
    session.tick(fact(phase=3,button=6))
    session.tick(fact(phase=1,button=1))
    session.clock[0]+=9
    state=session.tick(fact(phase=1,button=1))
    assert not state.running and state.fishing.completed==0 and not state.fishing.caught
    assert '持续未核对到账' in state.current_action
    assert session.actions==['cast','pull','cast']


def test_hook_acknowledged_before_icon_change_keeps_cast_ready_transition(session):
    controller.reset_controller_for_tests()
    controller.start_life(task=LifeTask('fishing'),snapshot=LifeSnapshot(True),now=1)
    session.tick(fact())
    session.tick(fact(phase=1,button=1))
    session.tick(fact(phase=2,button=7))
    state=session.tick(fact(phase=1,button=1))
    assert state.fishing.pull_confirmed and session.actions==['cast','pull']
    state=session.tick(fact(phase=1,button=6))
    assert session.actions==['cast','pull','cast']
    assert state.fishing.pending=='cast' and len(state.fishing.awaiting_loot)==1


def test_idle_after_navigation_seeks_cast_with_drag_instead_of_reopening_profile(session):
    session.prepare_rod()
    state=session.tick(fact(button=4))
    assert state.running and session.walks==[True] and not session.actions
    assert len(session.navigations)==0
    session.reader.seek_result=fact()
    state=session.tick(fact(button=4))
    assert session.actions==['cast'] and state.fishing.pending=='cast'
    assert len(session.navigations)==0


def test_pause_resume_preserves_cast_latch_and_rejects_late_generation_commit(session):
    session.prepare_rod()
    state = session.tick()
    controller.pause_life()
    paused = controller.get_controller()
    assert paused.fishing.pending == 'cast'
    assert controller.resume_life().fishing.pending == 'cast'
    session.tick()
    assert session.actions == ['cast']
    controller.start_life(task=LifeTask('fishing'), snapshot=LifeSnapshot(True), now=2)
    assert not controller.update_fishing(state.fishing, 'old', run_started_at=1)
    copied = controller.get_controller()
    copied.fishing.caught['fake'] = 10
    assert not controller.get_controller().fishing.caught


def test_old_idle_or_covered_page_never_replays_navigation(session, monkeypatch):
    session.prepare_rod()
    session.clock[0] += 9
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',
                        lambda: SimpleNamespace(fresh=True, stp=0, timestamp=1))
    session.tick(fact(button=4))
    assert len(session.navigations) == 0
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',
                        lambda: SimpleNamespace(fresh=True, stp=0, timestamp=session.clock[0]))
    row = fact(button=4)
    row['hud_idle_page'] = False
    session.tick(row)
    assert len(session.navigations) == 0


def test_expired_cast_before_mouse_down_can_reenter_and_use_the_new_prompt(session, monkeypatch):
    session.prepare_rod()
    attempts = []
    def dispatch(*args, **kwargs):
        attempts.append(args[3])
        if len(attempts) == 1:raise runtime.FishingPromptExpired('抛竿按钮已退出')
        return True
    monkeypatch.setattr(runtime, '_dispatch', dispatch)
    state = session.tick()
    assert state.running and not state.fishing.pending
    session.reader.seek_result=fact()
    state = session.tick(fact(button=4))
    assert len(session.navigations)==0 and session.walks
    assert attempts == ['cast', 'cast'] and state.fishing.pending == 'cast'


@pytest.mark.parametrize('delay_ticks',[1,10,20])
def test_initial_idle_seeks_immediately_and_clicks_when_icon_arrives(session,delay_ticks):
    for _ in range(delay_ticks):session.tick(fact(button=4))
    assert not session.actions and not session.navigations and session.walks
    session.tick(fact())
    assert session.actions==['cast'] and not session.navigations


def test_finished_round_seeks_drag_without_opening_profile(session):
    controller.reset_controller_for_tests()
    controller.start_life(task=LifeTask('fishing'),snapshot=LifeSnapshot(True),now=1)
    session.tick(fact())
    session.tick(fact(phase=1,button=1))
    session.tick(fact(phase=2,button=7))
    for _ in range(20):state=session.tick(fact(phase=3,button=4,inventory={'鱼':2}))
    assert session.walks and not session.navigations
    assert session.actions==['cast','pull']
    session.tick(fact(phase=3,button=6,inventory={'鱼':2}))
    assert session.actions==['cast','pull','cast'] and not session.navigations


@pytest.mark.parametrize('stp,fresh',[(1,True),(0,False)])
def test_missing_cast_requires_fresh_idle_after_window(session,monkeypatch,stp,fresh):
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',lambda:SimpleNamespace(stp=stp,fresh=fresh))
    for _ in range(30):session.tick(fact(button=4))
    assert not session.navigations and not session.actions


@pytest.mark.parametrize('node',['unknown','gather_detail:河口釣魚場'])
def test_non_hud_page_never_opens_navigation(session,monkeypatch,node):
    from mm_assist.life_plan.game_stop import ClientGeometry
    monkeypatch.setattr('mm_assist.life_plan.game_stop.sample_client',lambda *a:ClientGeometry((720,960)))
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation',lambda *a,**k:SimpleNamespace(node=node))
    row=fact(button=4);row['hud_idle_page']=False
    session.tick(row)
    assert not session.navigations and not session.walks


@pytest.mark.parametrize('stage',['arrived','round'])
@pytest.mark.parametrize('hold_s',[0,9])
def test_drag_is_released_before_cast_at_only_the_requested_positions(session,monkeypatch,stage,hold_s):
    if stage=='arrived':session.prepare_rod()
    else:
        controller.reset_controller_for_tests()
        controller.start_life(task=LifeTask('fishing'),snapshot=LifeSnapshot(True),now=1)
        session.tick(fact())
        session.tick(fact(phase=1,button=1))
        session.tick(fact(phase=2,button=7))
    events=[]
    monkeypatch.setattr(runtime,'_seek_cast_with_drag',session.seek_native)
    row=fact(phase=3 if stage=='round' else 5,button=4,inventory={'鱼':2})
    def drag(win,*points,until,**kwargs):
        assert points==(480,252,480,144) and not until()
        events.append('mouse down')
        try:
            session.clock[0]+=hold_s
            session.reader.current=fact(phase=row['data']['phase_raw'],button=6,inventory={'鱼':2})
            assert until()
        finally:events.append('mouse up')
    monkeypatch.setattr('mm_assist.safety.input.drag_client',drag)
    monkeypatch.setattr(runtime,'_dispatch',lambda *a,**k:events.append(a[3]) or True)
    state=session.tick(row)
    assert events==['mouse down','mouse up','cast'] and state.fishing.pending=='cast'
    assert len(session.navigations)==0


@pytest.mark.parametrize('end',['missing','owner','stp','popup','pause','stop'])
def test_drag_seek_exits_without_clicking_when_context_changes(session,monkeypatch,end):
    session.prepare_rod()
    monkeypatch.setattr(runtime,'_seek_cast_with_drag',session.seek_native)
    sample=SimpleNamespace(fresh=True,stp=0,timestamp=session.clock[0]+.1)
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',lambda:sample)
    events=[]
    def drag(win,*points,until,**kwargs):
        assert not until()
        events.append('down')
        try:
            if end=='missing':session.reader.current=None
            elif end=='owner':session.reader.current['identity'][5]+=1
            elif end=='stp':
                sample.stp=1
            elif end=='popup':session.reader.current['popup']={'target_focused':True}
            else:controller.pause_life(reason='停止操作' if end=='stop' else '')
            assert until()
        finally:events.append('up')
    monkeypatch.setattr('mm_assist.safety.input.drag_client',drag)
    state=session.tick(fact(button=4))
    assert events==['down','up'] and not session.actions
    if end=='owner':assert not state.running
    if end in {'pause','stop'}:assert state.paused


@pytest.mark.parametrize('stp,fresh,timestamp',[(1,True,1000),(0,False,1000),(0,True,1)])
def test_drag_seek_requires_fresh_idle_after_arrival(session,monkeypatch,stp,fresh,timestamp):
    session.prepare_rod()
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp',lambda:SimpleNamespace(stp=stp,fresh=fresh,timestamp=timestamp))
    session.tick(fact(button=4))
    assert not session.walks and not session.actions


def test_last_requested_round_does_not_walk_waiting_for_another_cast(session):
    session.tick(fact())
    session.tick(fact(phase=1,button=1))
    session.tick(fact(phase=2,button=7))
    state=session.tick(fact(phase=3,button=4,inventory={'鱼':2}))
    assert not state.running and state.fishing.completed==1 and not session.walks
    assert session.actions==['cast','pull']


def test_drag_points_follow_current_capture_and_reject_unknown_aspect():
    evidence=json.loads((Path(__file__).parent/'fixtures/fishing_drag_current_20261211.json').read_text(encoding='utf8'))
    assert tuple(evidence['normalized_points'])==runtime.FISHING_SEEK_DRAG
    w,h=evidence['client_size']
    assert runtime._seek_drag_points(SimpleNamespace(width=w,height=h))==tuple(evidence['client_points'])
    assert runtime._seek_drag_points(SimpleNamespace(width=w//2,height=h//2))==tuple(v//2 for v in evidence['client_points'])
    with pytest.raises(ValueError):runtime._seek_drag_points(SimpleNamespace(width=1920,height=1080))


def test_dispatch_rechecks_native_identity_position_and_popup_direction(monkeypatch):
    calls = []
    monkeypatch.setattr(runtime.time, 'time', lambda: 100.)
    monkeypatch.setattr('mm_assist.safety.input.click_client', lambda *args, **kw: calls.append(args[1:]) or True)
    win = SimpleNamespace(hwnd=11, width=960, height=720)
    original = fact()
    current = deepcopy(original)
    reader = SimpleNamespace(read_fishing_state=lambda *a, **k: current)
    assert runtime._dispatch(reader, win, original, 'cast', cancelled=lambda: False)
    assert calls == [(840, 640)]
    current['buttons']['cast']['rect'][0] += 5
    with pytest.raises(ValueError):runtime._dispatch(reader, win, original, 'cast', cancelled=lambda: False)
    current = deepcopy(original)
    current['identity'][5] = 90
    with pytest.raises(ValueError):runtime._dispatch(reader, win, original, 'cast', cancelled=lambda: False)
    current = deepcopy(original)
    current['data']['builtin_auto'] = True
    with pytest.raises(ValueError):runtime._dispatch(reader, win, original, 'cast', cancelled=lambda: False)
    current = deepcopy(original)
    current['popup'] = {'target_focused': False, 'buttons': {'confirm': original['buttons']['cast']}}
    with pytest.raises(ValueError):runtime._dispatch(reader, win, current, 'confirm', cancelled=lambda: False)
    assert len(calls) == 1


@pytest.mark.parametrize('action',['cast','pull'])
def test_pointer_move_before_down_yields_and_rechecks_without_stopping_or_duplicating(session,monkeypatch,action):
    from mm_assist.safety.input import ClickPointerMoved
    if action=='pull':session.tick(fact(phase=1,button=1))
    row=fact(phase=2 if action=='pull' else 1 if action=='mode' else 5,
             button=7 if action=='pull' else 1 if action=='mode' else 6,auto=action in {'mode','confirm'})
    if action=='mode':row['buttons']['mode']={'usable':True}
    if action=='confirm':row['popup']={'target_focused':True,'buttons':{}}
    attempts=[]
    def dispatch(*args,**kwargs):
        attempts.append(args[3])
        if len(attempts)==1:raise ClickPointerMoved('click_pointer_moved: yield to mouse input')
        return True
    monkeypatch.setattr(runtime,'_dispatch',dispatch)
    state=session.tick(row)
    assert state.running and not state.paused and not state.fishing.stopped
    assert not state.fishing.pending
    assert not session.navigations
    session.tick(row)
    assert attempts==[action]
    session.clock[0]+=.8
    session.tick(row)
    session.tick(row)
    assert attempts==[action,action]


def test_pointer_yield_does_not_resume_manual_pause(session,monkeypatch):
    from mm_assist.safety.input import ClickPointerMoved
    attempts=[]
    def dispatch(*a,**k):
        attempts.append(True)
        raise ClickPointerMoved('click_pointer_moved')
    monkeypatch.setattr(runtime,'_dispatch',dispatch)
    session.tick(fact())
    controller.pause_life()
    session.clock[0]+=1
    state=session.tick()
    assert state.paused and attempts==[True]


def test_untyped_input_failure_keeps_uncertain_dispatch_reserved_and_stops(session,monkeypatch):
    def dispatch(*a,**k):raise RuntimeError('click_pointer_moved: uncertain origin')
    monkeypatch.setattr(runtime,'_dispatch',dispatch)
    state=session.tick(fact())
    assert not state.running and state.fishing.pending=='cast'


def test_fishing_uses_dedicated_prepare_and_original_single_pump_without_facility_scan(session, monkeypatch):
    from mm_assist.life_plan import bar_ui
    controller.reset_controller_for_tests()
    monkeypatch.setattr(bar_ui, '_PUMP', None)
    reads = []
    monkeypatch.setattr(runtime, 'take_fishing_snapshot', lambda **kw: reads.append(kw) or LifeSnapshot(True))
    def forbidden(*args, **kwargs):raise AssertionError('fishing ran the facility planner')
    monkeypatch.setattr('mm_assist.life_plan.snapshot.take_snapshot', forbidden)
    assert bar_ui.start_life_prepare(None, None, task=LifeTask('fishing'))
    worker = bar_ui._PUMP
    if worker is not None:worker.join(timeout=2)
    state = controller.get_controller()
    assert state.running and state.current.kind == 'fishing' and reads
    monkeypatch.setattr(controller, 'tick_facility_progress', forbidden)
    monkeypatch.setattr(bar_ui, '_maybe_idle_stall', forbidden)
    monkeypatch.setattr(bar_ui, '_watch_game_wait', lambda: '')
    monkeypatch.setattr(bar_ui, '_resolve_life_win', lambda *args: session.win)
    pumps = []
    def pump(*args, **kwargs):
        pumps.append(controller.get_controller().current.kind)
        controller.pause_life()
    monkeypatch.setattr(bar_ui, 'pump_life_once', pump)
    bar_ui._pump_loop(None, None)
    assert pumps == ['fishing'] and controller.get_controller().paused
