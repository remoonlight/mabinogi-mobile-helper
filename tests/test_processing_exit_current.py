import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.life_execute.ui_logic import resolve_navigation
from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.ui_stack import UiStackSnap


def standalone_view():
    raw = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/facility_standalone_20261207.json').read_text('utf8'))
    return NS(ui_stack_names=raw['ui_stack_names'], ui_stack_ready=True,
              ui_stack_ts=time.time(), mmml_view=raw['mmml_view'])


def test_captured_standalone_facility_is_recognized_without_hub_popup():
    result = node_inspect.compute_inspect(np.zeros((1200, 1600, 3), np.uint8), view=standalone_view())
    assert result['node'] == 'facility:wood' and result['process_mem']


def test_facility_exit_uses_native_return_without_image_matching(monkeypatch):
    view = standalone_view()
    def forbidden(*a, **k):
        pytest.fail('native facility exit requested image matching')
    monkeypatch.setattr(ui_nav, '_match', forbidden)
    frame = np.zeros((1200, 1600, 3), np.uint8)
    button = view.mmml_view['named_buttons']['返回']
    x, y, w, h = button['rect']
    vw, vh = view.mmml_view['screen_size']
    assert ui_nav.locate_edge({'id': 'facility_back_craft_hub'}, frame, memory_view=view.mmml_view) == (
        round((x + w / 2) * 1600 / vw), round((y + h / 2) * 1200 / vh))


def test_standalone_native_exit_reaches_hud_and_clears_its_budget(monkeypatch):
    from mm_assist.life_execute import ui_act
    from mm_assist.life_execute.ui_logic import UiWhere
    from mm_assist.safety import autofarm_gates as gates
    monkeypatch.setattr(ui_act, 'stack_has_facility_result', lambda **_: False)
    monkeypatch.setattr(ui_act, 'stack_has_common_popup', lambda **_: False)
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('native exit used image'))
    frame = np.zeros((1200, 1600, 3), np.uint8)
    gates.reset_stage_gates_for_tests()
    try:
        for _ in range(3):
            ui_nav.reset_edge_memo_for_tests()
            clicks = []
            def resolve(_):
                if clicks:
                    return UiWhere('main_hud', 0, 0, 0, 'fixture', stack_ready=True,
                                   stack_sampled_ts=time.time())
                view = standalone_view()
                record = node_inspect.compute_inspect(frame, view=view)
                return UiWhere(record['node'] or 'unknown', 1, 0, 0, 'direct+mem',
                               stack_ready=True, stack_names=tuple(view.ui_stack_names),
                               stack_sampled_ts=view.ui_stack_ts, mmml_view=view.mmml_view)
            result = ui_nav.ensure_node('main_hud', grab=lambda: frame, resolve=resolve,
                click=lambda x, y: clicks.append((x, y)) or True, sleep_fn=lambda _: None)
            assert result.ok and clicks == [(1552, 48)]
            assert gates._stage_counts['facility_back_craft_hub'] == 0
    finally:
        gates.reset_stage_gates_for_tests()
        ui_nav.reset_edge_memo_for_tests()


@pytest.mark.parametrize('change', ['missing', 'disabled', 'wrong_profile', 'wrong_size', 'old_capture'])
def test_invalid_native_return_cannot_fall_back_to_image(monkeypatch, change):
    view = standalone_view().mmml_view
    if change == 'missing':
        del view['named_buttons']['返回']
    elif change == 'disabled':
        view['named_buttons']['返回']['usable'] = False
    elif change == 'wrong_profile':
        view['profile'] = 'result'
    elif change == 'wrong_size':
        view['screen_size'] = [1000, 1000]
    else:
        from test_native_recipe_page import current_view
        view = current_view('facility').mmml_view
    def forbidden(*a, **k):
        pytest.fail('unavailable native return fell back to image')
    monkeypatch.setattr(ui_nav, '_match', forbidden)
    assert ui_nav.locate_edge({'id': 'facility_back_craft_hub'}, np.zeros((1200, 1600, 3), np.uint8),
                              memory_view=view) is None


@pytest.mark.parametrize('change', ['none', 'stale', 'error', 'unready', 'foreign_stack'])
def test_standalone_facility_navigation_rechecks_post_read_stack(change):
    view = standalone_view()
    before = UiStackSnap(names=view.ui_stack_names, ready=True, sampled_ts=time.time())
    after = copy.deepcopy(before)
    if change == 'stale':
        after.sampled_ts -= 5
    elif change == 'error':
        after.error = 'stack_read_reused'
    elif change == 'unready':
        after.ready = False
    elif change == 'foreign_stack':
        after.names.append('UnknownPopup')
    snaps = iter([before, after])
    reader = NS(_h=1, read=lambda **_: next(snaps), read_mmml_ui=lambda _: None,
                read_facility_ui=lambda: copy.deepcopy(view.mmml_view))
    result = resolve_navigation(np.zeros((1200, 1600, 3), np.uint8), reader=reader)
    assert result.node == ('facility:wood' if change == 'none' else 'unknown')


@pytest.mark.parametrize('change', ['stale', 'unready', 'foreign_stack', 'duplicate', 'foreign_parent'])
def test_standalone_facility_still_requires_current_uncovered_stack(change):
    view = standalone_view()
    if change == 'stale':
        view.ui_stack_ts -= 5
    elif change == 'unready':
        view.ui_stack_ready = False
    elif change == 'foreign_stack':
        view.ui_stack_names.append('UnknownPopup')
    elif change == 'duplicate':
        view.ui_stack_names.append('AlteringFacilityPopupUIInstance')
    else:
        view.ui_stack_names.append('CraftingFacilityPopupUIInstance')
    assert node_inspect._native_process_node(np.zeros((1200, 1600, 3), np.uint8), view) == ''
