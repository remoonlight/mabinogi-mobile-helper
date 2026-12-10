import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.benchmarks import transition_accept as tool
from mm_assist.life_execute import ui_logic

FRAME = np.zeros((1440, 1920, 3), np.uint8)


@pytest.fixture
def observation(monkeypatch):
    current = NS(node='unknown', stack_ready=False, stack_sampled_ts=time.time(), mmml_view={})
    def resolve(frame, *, native_only=False):
        assert native_only
        return current
    monkeypatch.setattr(ui_logic, 'resolve_navigation', resolve)
    def forbidden(*a, **k):
        pytest.fail('transition page used image/OCR')
    for name in ('match_template',):
        monkeypatch.setattr('mm_assist.platform.match.' + name, forbidden)
    return current


def test_page_confirmation_uses_current_native_node(observation):
    for node, want in [('main_hud', 'main_hud'), ('system_menu', 'system_menu'),
                       ('inventory', 'inventory'), ('profile:info', 'profile'),
                       ('life_grid', 'life_grid'), ('gather_skill:mine', 'gather_skill'),
                       ('gather_detail:礦脈', 'gather_detail')]:
        observation.node = node
        observation.stack_ready = True
        observation.stack_sampled_ts = time.time()
        assert tool.confirm_node_from_frame(FRAME, want)
        assert not tool.confirm_node_from_frame(FRAME, 'unregistered')


def test_unready_old_and_future_observations_cannot_confirm_page(observation):
    observation.node = 'main_hud'
    for ready, offset in [(False, 0), (True, -10), (True, 10)]:
        observation.stack_ready = ready
        observation.stack_sampled_ts = time.time() + offset
        assert not tool.confirm_node_from_frame(FRAME, 'main_hud')


def test_native_node_overrides_probe_and_preference_without_mutating_probe(observation):
    observation.node = 'system_menu'
    observation.stack_ready = True
    graph = tool.load_ui_transition_graph()
    probe = {'inventory_open': True, 'menu_open': False, 'profile_open': True}
    original = copy.deepcopy(probe)
    assert tool.resolve_node_id(probe, FRAME, graph, prefer='life_grid') == 'system_menu'
    assert probe == original
    observation.node = 'unknown'
    observation.stack_ready = False
    assert tool.resolve_node_id({}, FRAME, graph) is None


def test_skill_item_entry_uses_recorded_native_geometry(observation):
    native = json.loads((Path(__file__).parent/'fixtures/living_skill/mine.json').read_text('utf8'))['fact']
    found = tool._click_gather_item_entry(FRAME, skill='mine', item_name='礦脈',
                                         memory_view=native, screen_origin=(10, 20))
    assert found['accepted'] and found['click'] == {'client': [1440, 938], 'screen': [1450, 958]}
    missing = tool._click_gather_item_entry(FRAME, skill='mine', item_name='礦脈')
    assert not missing['accepted'] and missing['click'] is None


@pytest.mark.parametrize('item,expected', [('礦脈', True), ('鐵礦脈', False)])
def test_detail_arrival_requires_current_skill_and_item(observation, monkeypatch, item, expected):
    observation.node = 'gather_detail:' + item
    observation.stack_ready = True
    observation.mmml_view = {'profile': 'skill_detail', 'skill_id': 'mine', 'item_name': item}
    def forbidden(*a, **k):
        pytest.fail('already open detail dispatched input')
    monkeypatch.setattr(tool.time, 'sleep', lambda _: None)
    assert tool._ensure_gather_detail_page(None, skill='mine', item_name='礦脈', method='sendinput',
        origin=(0, 0), root=None, run_one_click=forbidden, grab_client=lambda _: FRAME, deadline_s=.01) is expected


def test_cached_arrival_cannot_override_current_native_page(observation, tmp_path):
    from test_transition_accept import _write_inspect, _write_state_ui
    _write_inspect(tmp_path, 'system_menu', zh='菜单')
    _write_state_ui(tmp_path, stp=0)
    observation.node = 'main_hud'
    observation.stack_ready = True
    judged = tool.apply_inspect_arrival(want_to='system_menu', key_before=None,
                                       frame=FRAME, root=tmp_path)
    assert not judged['pair_ok'] and 'transition:native_page_pending' in judged['fail_tags']


def test_recovery_never_treats_missing_native_observation_as_hud(observation, monkeypatch):
    monkeypatch.setattr(tool.time, 'sleep', lambda _: None)
    def forbidden(*a, **k):
        pytest.fail('unknown page dispatched recovery input')
    win = NS(left=0, top=0)
    assert not tool.recover_to_main_hud(win, graph=tool.load_ui_transition_graph(),
        manifest=tool.load_manifest(), method='sendinput', root=None, run_one_click=forbidden,
        grab_client=lambda _: FRAME, read_state_ui=lambda **_: None, max_rounds=2)


def test_recorded_profile_controls_reach_page_check_through_real_native_resolver(monkeypatch):
    from mm_assist.memory.readers import ui_stack
    native = {}
    category = [0]
    class Reader:
        _h = 1
        def read(self, **kwargs):
            return ui_stack.UiStackSnap(names=['NewProfileUIInstance'], ready=True,
                sampled_ts=time.time(), process_identity=native['process_identity'],
                profile_category=category[0], profile_identity=tuple(native['identity'][1:3]))
        def read_mmml_ui(self, *args):
            return native
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', Reader)
    def forbidden(*a, **k):
        pytest.fail('native profile confirmation used image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    for name, value, want in [('profile_info', 0, 'profile'), ('profile_life', 2, 'life_grid')]:
        native.clear()
        native.update(json.loads((Path(__file__).parent/'fixtures/mmml_controls'/f'{name}.json').read_text('utf8'))['fact'])
        category[0] = value
        assert tool.confirm_node_from_frame(FRAME, want)


def test_registered_skill_entry_uses_mmml_geometry(observation):
    native = json.loads((Path(__file__).parent/'fixtures/mmml_controls/profile_life.json').read_text('utf8'))['fact']
    observation.node = 'life_grid'
    observation.stack_ready = True
    observation.mmml_view = native
    loc = tool.resolve_locator('life_grid_skill_gather_detail', skill='mine', manifest=tool.load_manifest())
    result = tool.locate_click_point(loc, FRAME, screen_origin=(10, 20))
    assert result['accepted'] and result['status'] == 'memory'
    assert result['click'] == {'client': [737, 286], 'screen': [747, 306]}


def test_native_entry_missing_disabled_or_wrong_page_has_no_image_fallback(observation):
    raw = json.loads((Path(__file__).parent/'fixtures/mmml_controls/profile_life.json').read_text('utf8'))['fact']
    loc = tool.resolve_locator('life_grid_skill_gather_detail', skill='mine', manifest=tool.load_manifest())
    for fault in ('missing', 'disabled', 'wrong_page'):
        native = copy.deepcopy(raw)
        observation.node = 'profile:info' if fault == 'wrong_page' else 'life_grid'
        observation.stack_ready = True
        if fault == 'missing':
            native['buttons'].clear()
        elif fault == 'disabled':
            native['buttons']['採礦']['usable'] = False
        observation.mmml_view = native
        result = tool.locate_click_point(loc, FRAME)
        assert not result['accepted'] and result['click'] is None
