from mm_assist.life_execute.ui_logic import UiTarget
import copy
import time
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_execute import ui_logic, ui_nav
from mm_assist.life_plan import bar_ui, controller
from mm_assist.memory.readers import ui_stack
from mm_assist.platform.window import WindowInfo
from mm_assist.safety import autofarm_gates as gates
from mm_assist.safety import input as inputs, lease
from test_frame_free_navigation import grid
from test_network_wait import waiting


@pytest.fixture
def navigation(waiting,grid,monkeypatch):
    w=waiting;native,reader=grid
    ui_nav.reset_edge_memo_for_tests();gates.reset_stage_gates_for_tests()
    state=NS(fault='',late_fault='',changed=False,clicked=False,inputs=[],native_reads=[],events=[])
    height,width=w.clear.shape[:2]
    state.win=WindowInfo(123,'declared network native UI',0,0,width,height)
    changed_size=ClientGeometry((height,width+12))
    original_read=reader.read
    def read(**kwargs):
        state.native_reads.append(w.clock[0]);snap=original_read(**kwargs)
        target=w.m._NATIVE_TARGET.get()
        if state.late_fault and target is not None and target[4] is not None:
            if state.late_fault=='process':snap.process_identity={**snap.process_identity,'birth':0}
            elif state.late_fault=='stack':snap.names=[*snap.names,'UnknownPopup']
            elif state.late_fault=='stale':snap.sampled_ts-=10
            elif state.late_fault=='geometry':state.win.width+=1
            elif state.late_fault=='pause':controller.pause_life()
        return snap
    monkeypatch.setattr(reader,'read',read)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    def pid(hwnd):
        target=w.m._NATIVE_TARGET.get()
        changed=state.late_fault=='window_pid' and target is not None and target[4] is not None
        return native['game_pid']+int(changed)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd',pid)
    real_resolve=ui_logic.resolve_navigation
    def observe(frame=None,**kwargs):
        return real_resolve(frame,reader=reader,**kwargs)
    monkeypatch.setattr(ui_nav,'resolve_navigation',observe)
    def resolve(frame):
        if state.clicked:
            return ui_logic.UiWhere('gather_skill:mine',1,0,0,'direct+mem',stack_ready=True,
                stack_sampled_ts=time.time(),stack_names=['LivingSkillUIState','LivingSkillUIInstance'],
                mmml_view={'profile':'skill','skill_id':'mine','buttons':{}})
        return observe(frame,native_only=True)
    def mutate():
        if state.changed:return
        state.changed=True
        if state.fault=='moved':native['buttons']['採礦']['rect'][0]+=100
        elif state.fault=='control':native['buttons']['採礦']['control']+=0x100
        elif state.fault=='owner':native['identity'][2]+=0x100
        elif state.fault=='birth':native['process_identity']['birth']+=1
        else:reader.fault=state.fault
    captures=[]
    def capture(*args):
        captures.append(w.clock[0])
        if len(captures)==1:return w.clear
        if w.clock[0]<4:return w.toast
        mutate()
        if state.fault=='frame_size':return changed_size
        return w.clear
    monkeypatch.setattr(w.m,'_capture',capture)
    monkeypatch.setattr('mm_assist.jobs.bar.click_owner_block_reason',lambda:'')
    monkeypatch.setattr(lease,'require_action',lambda *a,**k:state.events.append('authorization'))
    def forbidden(*a,**kwargs):pytest.fail('native target recheck requested pixels')
    monkeypatch.setattr(w.m.cv2,'cvtColor',forbidden)
    monkeypatch.setattr(w.m.cv2,'matchTemplate',forbidden)
    def click(x,y):
        inputs._guard_before_input('click',state.win,method='sendinput',client_xy=(x,y))
        state.inputs.append((x,y));state.clicked=True;return True
    @w.m.guard_life_pump
    def work(cfg,win):
        return ui_nav.ensure_node(UiTarget('gather_skill', skill_id='mine'),grab=lambda:w.clear,click=click,
            native_only=True,resolve=resolve,sleep_fn=lambda _:None)
    state.run=lambda:work(None,state.win);state.captures=captures;state.w=w;state.native=native;state.reader=reader
    yield state
    ui_nav.reset_edge_memo_for_tests();gates.reset_stage_gates_for_tests()


def test_formal_navigation_rechecks_owned_target_after_network_without_pixels(navigation):
    state=navigation
    result=state.run()
    assert result.ok,result
    assert state.inputs and len(state.inputs)==1 and state.w.clock[0]==pytest.approx(4.)
    assert any(t>=4 for t in state.native_reads) and state.events==['authorization']
    assert controller.get_controller().current.id=='p1'


@pytest.mark.parametrize('fault',['moved','control','owner','birth','unready','covered','transition','process','stale','missing','changed_fact','frame_size'])
def test_same_geometry_cannot_reuse_a_changed_native_target(navigation,fault):
    state=navigation;state.fault=fault
    with pytest.raises(RuntimeError,match='click_ui_not_ready'):
        state.run()
    assert state.inputs==[] and state.events==[] and state.w.clock[0]==pytest.approx(4.)
    assert not gates._stage_counts.get('life_grid_skill_gather_detail',0)


@pytest.mark.parametrize('fault',['process','stack','stale','geometry','pause','window_pid'])
def test_input_boundary_rechecks_the_native_observation(navigation,fault):
    state=navigation;state.late_fault=fault
    with pytest.raises(RuntimeError,match='click_ui_not_ready') as refused:
        state.run()
    assert bar_ui._known_input_layer_refusal(str(refused.value))
    assert state.inputs==[] and state.events==['authorization']
    assert not gates._stage_counts.get('life_grid_skill_gather_detail',0)


def test_native_target_scope_does_not_survive_new_watch(waiting):
    w=waiting;state=controller.get_controller();watch=w.m.GameStopWatch(None,NS(hwnd=123),state)
    watch.network_wait_s=4
    watch.network_after_frame=NS(shape=(1440,1920,3))
    token=w.m._WATCH.set(watch);called=[]
    try:
        with w.m.native_target_input((10,20),lambda:called.append(1) or object(),(1920,1440)):
            assert w.m.network_input_unchanged((10,20))
            other=w.m.GameStopWatch(None,NS(hwnd=123),state);other.network_wait_s=4
            changed=w.m._WATCH.set(other)
            try:assert not w.m.network_input_unchanged((10,20))
            finally:w.m._WATCH.reset(changed)
            assert not w.m.network_input_unchanged((11,20))
        assert w.m._NATIVE_TARGET.get() is None and called==[1]
    finally:w.m._WATCH.reset(token)
