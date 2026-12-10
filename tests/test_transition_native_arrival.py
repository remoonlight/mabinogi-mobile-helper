from types import SimpleNamespace as NS
import copy
import json
from pathlib import Path

import numpy as np
import pytest

from mm_assist.benchmarks import transition_accept as tool


@pytest.fixture
def scene(monkeypatch):
    clock = [0.0]
    frames = []
    state = {'node': 'unknown', 'ready': False, 'stamp': 100.0}
    monkeypatch.setattr(tool.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(tool.time, 'time', lambda: 100 + clock[0])
    monkeypatch.setattr(tool.time, 'sleep', lambda n: clock.__setitem__(0, clock[0] + n))
    monkeypatch.setattr(tool, '_ARRIVE_S', .8)
    monkeypatch.setattr(tool, '_POLL_S', .1)

    def resolve(frame, *, native_only):
        assert native_only
        return NS(node=state['node'], stack_ready=state['ready'], stack_sampled_ts=state['stamp'])

    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation', resolve)
    def forbidden(*args, **kwargs):
        pytest.fail('native arrival used image/OCR or cached inspect')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    monkeypatch.setattr(tool, 'node_from_inspect', forbidden)
    def grab(win):
        frame = object()
        frames.append(frame)
        return frame
    return state, frames, grab, clock


@pytest.mark.parametrize('node', ['main_hud', 'system_menu', 'profile', 'life_grid', 'inventory', 'gather_detail'])
def test_target_wait_reads_native_page_without_template_match(scene, node):
    state, frames, grab, clock = scene
    state.update(node=node, ready=True)
    frame, probe = tool._wait_target(None, node, grab_client=grab,
        read_state_ui=lambda **kwargs: NS(menu_open=node!='main_hud'), root=None, stop_event=None)
    assert frame is frames[-1] and len(frames) == 2
    assert probe['menu_open'] == (node != 'main_hud')
    assert clock[0] < tool._ARRIVE_S


@pytest.mark.parametrize('fault', ['missing', 'wrong_page', 'stale', 'future'])
def test_target_wait_never_accepts_invalid_native_facts(scene, fault):
    state, frames, grab, clock = scene
    state.update(node='main_hud', ready=True)
    if fault == 'missing':
        state['ready'] = False
    elif fault == 'wrong_page':
        state['node'] = 'inventory'
    else:
        state['stamp'] = 50 if fault == 'stale' else 120
    frame, probe = tool._wait_target(None, 'main_hud', grab_client=grab,
        read_state_ui=lambda **kwargs: None, root=None, stop_event=None)
    assert frame is frames[-1]
    assert clock[0] >= tool._ARRIVE_S
    assert not tool.confirm_node_from_frame(frame, 'main_hud')


def test_target_wait_cancelled_before_capture(scene):
    state, frames, grab, clock = scene
    frame, probe = tool._wait_target(None, 'main_hud', grab_client=grab,
        read_state_ui=lambda **kwargs: None, root=None, stop_event=NS(is_set=lambda: True))
    assert frame is None and probe == {} and frames == []


def test_target_wait_rechecks_replacement_page_after_settle(scene):
    state, frames, grab, clock = scene
    state.update(node='main_hud', ready=True)
    def capture(win):
        if frames:
            state['node'] = 'inventory'
        return grab(win)
    frame, probe = tool._wait_target(None, 'main_hud', grab_client=capture,
        read_state_ui=lambda **kwargs: None, root=None, stop_event=None)
    assert frame is frames[-1] and len(frames) == 2
    assert not tool.confirm_node_from_frame(frame, 'main_hud')


@pytest.mark.parametrize('result', ['arrived', 'wrong_page', 'missing', 'stale'])
def test_suite_uses_native_locator_and_postcondition(monkeypatch, tmp_path, result):
    from mm_assist.memory.readers import ui_stack
    from mm_assist.life_execute import ui_logic

    clock, clicked = [100.0], []
    states = [json.loads((Path(__file__).parent/'fixtures/mmml_controls'/f'{name}.json').read_text('utf-8'))['fact']
              for name in ('profile_info', 'profile_life')]
    graph, plan = tool.load_ui_transition_graph(), tool.plan_suite()
    step = next(s for s in plan['steps'] if s['edge_id'] == 'profile_life_tab_life_grid')
    assert step['locator']['kind']=='native_edge' and step['locator']['resolved']
    plan['steps'] = [step]
    monkeypatch.setattr(tool, 'plan_suite', lambda **kw: plan)
    monkeypatch.setattr(tool, 'load_ui_transition_graph', lambda **kw: graph)
    monkeypatch.setattr(tool, '_ARRIVE_S', .8)
    monkeypatch.setattr(tool, '_POLL_S', .1)
    monkeypatch.setattr(tool.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(tool.time, 'time', lambda: clock[0])
    monkeypatch.setattr(tool.time, 'sleep', lambda n: clock.__setitem__(0, clock[0]+n))
    monkeypatch.setattr(tool, 'accept_env_enabled', lambda: True)
    monkeypatch.setattr(tool, 'require_inspect_readable', lambda **kw: {})
    monkeypatch.setattr(tool, 'load_config', lambda: NS(window=NS(title_substr='fixture')))
    monkeypatch.setattr(tool, 'node_from_inspect', lambda **kw:
        ('life_grid', 'life_grid', '生活技能', '') if clicked else ('profile', 'profile', '角色', ''))
    monkeypatch.setattr(ui_logic, 'ui_param_key', lambda **kw: ('profile', str(bool(clicked))))

    def native():
        return copy.deepcopy(states[int(bool(clicked) and result != 'wrong_page')])
    class Reader:
        _h = 1
        def read(self, **kw):
            fact = native()
            return ui_stack.UiStackSnap(names=['NewProfileUIInstance'],
                ready=not (clicked and result=='missing'),
                sampled_ts=50 if clicked and result=='stale' else clock[0],
                process_identity=fact['process_identity'],
                profile_category=int(bool(clicked) and result != 'wrong_page')*2,
                profile_identity=tuple(fact['identity'][1:3]))
        def read_mmml_ui(self, *args):
            return native()
    reader = Reader()
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    monkeypatch.setattr('mm_assist.benchmarks.live_click.run_one_click',
        lambda *a, **kw: clicked.append(kw['stage']) or {'ok': True})
    monkeypatch.setattr('mm_assist.jobs.bar.require_state_watch_running', lambda **kw: None)
    monkeypatch.setattr('mm_assist.safety.readonly.live_benchmark_env_enabled', lambda: True)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    win = NS(left=0, top=0, width=1920, height=1440, hwnd=1)
    monkeypatch.setattr('mm_assist.platform.window.find_window', lambda *a, **kw: win)
    monkeypatch.setattr('mm_assist.platform.window.bring_to_foreground', lambda *a, **kw: None)
    monkeypatch.setattr('mm_assist.platform.window.is_foreground', lambda *a, **kw: True)
    monkeypatch.setattr('mm_assist.platform.capture.grab_client', lambda *a, **kw: np.zeros((1440,1920,3),np.uint8))
    monkeypatch.setattr('mm_assist.perception.state_ui.read_state_ui',
        lambda **kw: NS(menu_open=True, profile_open=True, ui_stack_names=['NewProfileUIInstance']))
    def forbidden(*a, **kw):
        pytest.fail('full suite postcondition used image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    out = tool.run_suite(live=True, root=tmp_path)
    assert clicked == ['profile_life_tab_life_grid']
    assert out['pair_ok_count'] == int(result=='arrived')
    assert out['stopped_on'] == (None if result=='arrived' else 'profile_life_tab_life_grid')
    if result != 'arrived':
        assert 'transition:native_page_pending' in out['edges'][0]['fail_tags']
