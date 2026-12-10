import copy
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import medicine_process as process, ui_act
from mm_assist.memory.readers.facility_ui import select_facility_view
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests

from test_facility_memory import sample
from test_result_page_current import recorded_view


@pytest.mark.parametrize('case', ['missing_then_ready', 'changed_then_ready', 'timeout', 'pause', 'wrong_profile'])
def test_claim_waits_for_paired_result_widgets_without_repeating_claim(monkeypatch, case):
    reset_stage_gates_for_tests()
    facility = select_facility_view(sample('metal_arrived')['render'], 0)
    result = recorded_view().mmml_view
    result['facility'] = 'metal'
    state = {'claimed': False, 'reads': 0, 'clock': 0.0}
    clicks = []

    def memory():
        if not state['claimed']:
            return copy.deepcopy(facility)
        state['reads'] += 1
        if case == 'wrong_profile':
            return copy.deepcopy(facility)
        if case in {'timeout', 'pause'} or (case == 'missing_then_ready' and state['reads'] <= 2):
            return None
        if case == 'changed_then_ready' and state['reads'] == 1:
            return copy.deepcopy(facility)
        return copy.deepcopy(result)

    def click(x, y):
        clicks.append((x, y))
        state['claimed'] = True
        return True

    def confirm(click_fn, xy, label, **kwargs):
        assert kwargs['stage'] == '設施結果確認'
        assert kwargs['popup_names'] == frozenset({'FacilityResultUIInstance'})
        assert state['reads'] >= 4 and state['clock'] > 0
        click_fn(*xy)

    monkeypatch.setattr(process.time, 'monotonic', lambda: state['clock'])
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: case == 'pause' and state['clock'] > 0)
    monkeypatch.setattr(ui_act, 'stack_has_facility_result', lambda: state['claimed'])
    monkeypatch.setattr(ui_act, 'stack_has_facility_recipe', lambda: False)
    monkeypatch.setattr(ui_act, 'stack_has_common_popup', lambda **_: False)
    monkeypatch.setattr(ui_act, '_click_popup_and_verify', confirm)
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_page', lambda **_: '')
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_ui_node',
                        lambda **_: NS(node='unknown', facility_id=''))
    monkeypatch.setattr('mm_assist.platform.match.match_template',
                        lambda *a, **k: pytest.fail('result wait matched images'))
    try:
        out = process._run_process(None, facility='metal', recipe='', mode='claim', items={},
            do_click=click, read_items=None, grab=lambda: np.zeros((1440, 1920, 3), np.uint8),
            on_progress=None, root=None, sleep_fn=lambda s: state.update(clock=state['clock'] + s),
            read_stp=lambda: 0, defer_completion=True, memory_reader=memory)
        assert out.ok is (case in {'missing_then_ready', 'changed_then_ready'})
        assert clicks == ([(187, 1087), (960, 1354)] if out.ok else [(187, 1087)])
        assert state['clock'] <= 2.1
        if case == 'pause':
            assert out.status == 'cancel'
        elif case in {'timeout', 'wrong_profile'}:
            assert out.status == 'no_confirm_ui'
    finally:
        reset_stage_gates_for_tests()
