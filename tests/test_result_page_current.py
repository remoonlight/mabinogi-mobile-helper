from mm_assist.life_execute.ui_logic import UiTarget

from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.platform import match as _image_match
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import ui_logic
from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.ui_stack import UiStackSnap


def recorded_view():
    raw = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/result_page_20261207.json').read_text('utf8'))
    raw['ui_stack_ts'] = time.time()
    return NS(raw=raw, ui_stack_names=raw['ui_stack_names'], ui_stack_ready=True,
              ui_stack_ts=raw['ui_stack_ts'], mmml_view=raw['mmml_view'])


def test_current_result_page_reaches_all_shared_recognition_entries_without_images(monkeypatch):
    view = recorded_view()
    def forbidden(*a, **k):
        pytest.fail('result page requested image recognition')
    for name in ('match_template',):
        monkeypatch.setattr(_image_match, name, forbidden)
    record = node_inspect.compute_inspect(None, view=view)
    assert record['node'] == 'overlay' and record['popup_mem']
    assert record['cost']['tpl_n'] == record['cost']['ocr_n'] == 0
    assert ui_logic.node_from_mem(view)[0] == 'overlay'
    assert ui_logic.resolve_ui_node(view=view).node == 'overlay'
    assert not node_inspect.inspect_needs_grab('fine:facility', view=view)


@pytest.mark.parametrize('change', ['missing', 'stale', 'unready', 'error', 'blocked', 'foreign_parent',
                                   'duplicate', 'wrong_root', 'wrong_window', 'disabled', 'wrong_size'])
def test_result_page_requires_current_owned_usable_confirmation(monkeypatch, change):
    view = recorded_view()
    if change == 'missing':
        view.mmml_view = view.raw['mmml_view'] = None
    elif change == 'stale':
        view.ui_stack_ts = view.raw['ui_stack_ts'] = time.time() - 5
    elif change == 'unready':
        view.ui_stack_ready = view.raw['ui_stack_ready'] = False
    elif change == 'error':
        view.ui_stack_error = 'stack_read_reused'
    elif change == 'blocked':
        view.ui_stack_names.append('ClickShieldUIState')
    elif change == 'foreign_parent':
        view.ui_stack_names.append('CraftingFacilityPopupUIInstance')
    elif change == 'duplicate':
        view.ui_stack_names.append('FacilityResultUIInstance')
    elif change == 'wrong_root':
        view.mmml_view['view_root'][0] += 8
    elif change == 'wrong_window':
        view.mmml_view['window'] += 8
    elif change == 'disabled':
        view.mmml_view['buttons']['確認']['usable'] = False
    else:
        view.mmml_view['screen_size'] = [100, 100000]
    def forbidden(*a, **k):
        pytest.fail('unready result page requested image recognition')
    for name in ('match_template',):
        monkeypatch.setattr(_image_match, name, forbidden)
    record = node_inspect.compute_inspect(None, view=view)
    assert not record['node']
    assert ui_logic.node_from_mem(view)[0] == 'unknown'


def reader_for(view, after=None):
    before = UiStackSnap(names=view.ui_stack_names, ready=True, sampled_ts=time.time())
    snaps = iter([before, copy.deepcopy(before) if after is None else after])
    return NS(_h=1, read=lambda **_: next(snaps),
              read_mmml_ui=lambda _: copy.deepcopy(view.mmml_view))


@pytest.mark.parametrize('change', ['none', 'stale_after', 'error_after', 'changed_fact'])
def test_direct_result_recognition_requires_independent_after_proof(change):
    view = recorded_view()
    after = UiStackSnap(names=view.ui_stack_names, ready=True, sampled_ts=time.time())
    if change == 'stale_after':
        after.sampled_ts -= 5
    elif change == 'error_after':
        after.error = 'stack_read_reused'
    reader = reader_for(view, after)
    if change == 'changed_fact':
        facts = [copy.deepcopy(view.mmml_view) for _ in range(2)]
        facts[1]['buttons']['確認']['usable'] = False
        pending = iter(facts)
        reader.read_mmml_ui = lambda _: next(pending)
    result = ui_logic.resolve_navigation(np.zeros((1200, 1600, 3), np.uint8), reader=reader)
    assert result.node == ('overlay' if change == 'none' else 'unknown')


def test_pump_page_gate_allows_current_result_confirmation(monkeypatch):
    from mm_assist.life_plan import bar_ui
    view = recorded_view()
    frame = np.zeros((1200, 1600, 3), np.uint8)
    direct = ui_logic.resolve_navigation
    monkeypatch.setattr(ui_logic, 'resolve_navigation', lambda _: direct(frame, reader=reader_for(view)))
    monkeypatch.setattr('mm_assist.platform.capture.grab_client', lambda _: frame)
    monkeypatch.setattr('mm_assist.life_plan.game_stop.sample_client', lambda _: ClientGeometry(frame.shape[:2]))
    assert bar_ui._execution_page_ready(NS(hwnd=123))


@pytest.mark.parametrize('native_only', [False, True])
def test_current_result_navigates_through_real_confirmation_to_facility(monkeypatch, native_only):
    from mm_assist.life_execute import ui_act, ui_nav
    from mm_assist.safety import autofarm_gates as gates
    result_view = recorded_view()
    clicks = []
    frame = np.zeros((1200, 1600, 3), np.uint8)
    from test_processing_exit_current import standalone_view
    facility_view = standalone_view()
    facility_view.mmml_view['facility'] = 'food'
    def view():
        current = facility_view if clicks else result_view
        current.ui_stack_ts = time.time() + .001
        return current
    def resolve(_):
        current = view()
        return ui_logic.resolve_navigation(frame, reader=reader_for(current))
    monkeypatch.setattr(ui_act, 'stack_has_common_popup', lambda **_: False)
    monkeypatch.setattr(ui_act, 'stack_has_facility_result', lambda **_: not clicks)
    monkeypatch.setattr(ui_logic, 'wait_ui_params_refresh', lambda **_: True)
    monkeypatch.setattr(ui_act, 'read_state_ui', lambda **_: NS(fresh=True, pid_alive=True,
        raw={'ui_stack_names': view().ui_stack_names, 'ui_stack_ready': True,
             'ui_stack_ts': time.time() + .001}))
    monkeypatch.setattr('mm_assist.platform.match.match_template',
                        lambda *a, **k: pytest.fail('result navigation matched images'))
    gates.reset_stage_gates_for_tests()
    ui_nav.reset_edge_memo_for_tests()
    try:
        result = ui_nav.ensure_node(UiTarget('facility', facility='food'), grab=lambda: frame, resolve=resolve,
            click=lambda x, y: clicks.append((x, y)) or True, sleep_fn=lambda _: None,
            native_only=native_only)
        assert result.ok and clicks == [(800, 1128)]
        assert gates._stage_counts['設施結果確認'] == 0
    finally:
        gates.reset_stage_gates_for_tests()
        ui_nav.reset_edge_memo_for_tests()
