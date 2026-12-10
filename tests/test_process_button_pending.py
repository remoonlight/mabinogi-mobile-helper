import copy
import json
from pathlib import Path

import pytest
from mm_assist.life_plan.game_stop import ClientGeometry

from mm_assist.life_execute import medicine_process as process, ui_act, ui_logic
from mm_assist.life_plan.types import ExecuteResult


@pytest.mark.parametrize('case', ['transient', 'persistent', 'pause'])
def test_pre_dispatch_process_button_wait_is_bounded_and_does_not_reclick(monkeypatch, case):
    base = Path(__file__).parent / 'fixtures/mmml_controls'
    recipe = json.loads((base / 'dry_tea_recipe_pending_20261207.json').read_text('utf8'))['native']
    listing = json.loads((base / 'food_facility_20261207.json').read_text('utf8'))['fact']
    state = {'clock': 0., 'calls': 0, 'clicked': False}
    clicks, issued = [], []
    def locate(frame, **kwargs):
        state['calls'] += 1
        if state['calls'] in (2, 3) or case != 'transient' and state['calls'] > 1:
            return {'ok': False, 'error': 'not_available'}
        return {'ok': True, 'label': '加工', 'at_facility': True,
                'materials_ok': True, 'click_client': [1493, 1354]}
    def click(x, y):
        clicks.append((x,y)); state['clicked'] = True
        return True
    def sleep(seconds): state['clock'] += seconds
    monkeypatch.setattr(process.time, 'monotonic', lambda: state['clock'])
    monkeypatch.setattr(process, '_recipe_detail_open', lambda *a: True)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **k: ExecuteResult(True, 'at_node'))
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: case == 'pause' and state['clock'] > 0)
    monkeypatch.setattr(ui_act, 'stack_has_facility_result', lambda **k: False)
    monkeypatch.setattr(ui_act, 'stack_has_common_popup', lambda **k: False)
    monkeypatch.setattr(ui_act, 'stack_has_facility_recipe', lambda **k: not state['clicked'])
    monkeypatch.setattr(ui_logic, 'wait_ui_params_refresh', lambda **k: True)
    monkeypatch.setattr('mm_assist.perception.process_sense.locate_process_button', locate)
    result = process._run_process(None, facility='food', recipe='乾燥茶葉', mode='feed',
        items={'茶葉': 30}, facilities={'food': ()}, do_click=click,
        memory_reader=lambda: copy.deepcopy(listing if state['clicked'] else recipe),
        grab=lambda: ClientGeometry((1440,1920)), read_items=None,
        read_stp=lambda: 0, sleep_fn=sleep, defer_completion=True, on_progress=None, root=None,
        on_action_issued=lambda: issued.append(True))
    if case == 'transient':
        assert clicks == [(1493,1354)] and issued == [True] and result.action_issued
        assert result.status == 'feed_page_unverified'
    else:
        assert not clicks and not issued and not result.action_issued
        assert result.status == ('cancel' if case == 'pause' else 'no_process_btn')
        assert state['clock'] <= 2.1
