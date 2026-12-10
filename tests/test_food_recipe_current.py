import copy
import json
from pathlib import Path

import pytest

from mm_assist.life_execute import medicine_process, ui_act
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers.facility_ui import select_facility_view
from mm_assist.perception import process_sense


@pytest.fixture
def food_view(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('food recipe location used image/OCR')

    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    path = Path(__file__).parent / 'fixtures/mmml_controls/food_facility_20261207.json'
    raw = json.loads(path.read_text('utf-8'))
    assert raw['before']['process_identity'] == raw['after']['process_identity']
    assert raw['before']['names'] == raw['after']['names']
    assert raw['inputs'] == raw['screenshots'] == 0
    view = select_facility_view(raw['render'], 5)
    view['identity'] = raw['fact']['identity']
    assert all(view[key] == value for key, value in raw['fact'].items()
               if key not in {'game_pid','process_identity'})
    return view


@pytest.mark.parametrize(('name', 'point'), [
    ('泡水的米', [1690, 650]), ('飯', [864, 943]),
    ('乾燥茶葉', [1070, 943]), ('鮮奶油', [1690, 358]), ('麵粉', [1070, 358]),
])
def test_food_cards_locate_from_current_mmml_without_pixels(food_view, name, point):
    result = process_sense.locate_process_recipe(
        ClientGeometry((1440,1920)), facility='food', name=name, memory_view=food_view)
    assert result['ok'] and result['src'] == 'memory'
    assert result['click_client'] == point


@pytest.mark.parametrize(('change', 'error'), [
    ('disabled', 'not_available'), ('missing', 'not_found'),
    ('facility', 'wrong_facility'), ('root', 'invalid_memory_view'),
    ('size', 'invalid_memory_view'), ('recipe', 'recipe_open'),
])
def test_rice_card_rejects_invalid_native_evidence(food_view, change, error):
    if change == 'disabled':
        food_view['named_buttons']['泡水的米']['usable'] = False
    elif change == 'missing':
        del food_view['named_buttons']['泡水的米']
    elif change == 'facility':
        food_view['facility'] = 'medicine'
    elif change == 'root':
        food_view['view_root'][0] += 8
    elif change == 'size':
        food_view['screen_size'] = [1280, 720]
    else:
        food_view['profile'] = 'recipe'
    result = process_sense.locate_process_recipe(
        ClientGeometry((1440,1920)), facility='food', name='泡水的米', memory_view=food_view)
    assert not result['ok'] and result['error'] == error
    assert 'click_client' not in result


def test_rice_feed_executor_reaches_native_card_and_honors_click_refusal(food_view, monkeypatch):
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests

    reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'stack_has_facility_result', lambda **kwargs: False)
    clicks = []
    result = medicine_process._run_process(
        None, facility='food', recipe='泡水的米', mode='feed',
        items={'稻米': 30, '裝水的瓶子': 6}, facilities={'food': ()}, read_items=None,
        memory_reader=lambda: copy.deepcopy(food_view),
        do_click=lambda x, y: clicks.append((x, y)) or False,
        grab=lambda: ClientGeometry((1440,1920)), read_stp=lambda: 0,
        sleep_fn=lambda seconds: None, on_progress=None, root=None,
    )
    assert clicks == [(1690, 650)]
    assert not result.ok and not result.action_issued
