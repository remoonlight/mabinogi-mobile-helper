import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import obtain_gather, ui_act
from mm_assist.memory.readers.mmml_ui import select_buttons
from mm_assist.life_plan.types import ExecuteResult


def captured():
    return json.loads((Path(__file__).parent / 'fixtures/mmml_controls/inventory_obtain_high_log_20261207.json').read_text('utf8'))


def test_captured_obtain_retains_source_labels_on_their_actual_buttons():
    raw = captured()
    fact = select_buttons(raw['render'])
    assert fact['button_rows'] == raw['native']['button_rows']
    rows = [r for r in fact['button_rows'] if '成材樹' in r['labels']]
    assert len(rows) == 2 and len([r for r in rows if '推薦' in r['labels']]) == 1
    assert '成材樹' not in fact['buttons']
    raw['render']['elements'].reverse()
    assert select_buttons(raw['render']) == fact


@pytest.mark.parametrize('fault', ['', 'no_recommendation', 'two_recommendations', 'wrong_tree',
                                  'wrong_item', 'disabled', 'changed'])
def test_inventory_obtain_uses_only_unique_current_registered_tree(monkeypatch, fault):
    native = captured()['native']
    rows = [r for r in native['button_rows'] if '成材樹' in r['labels']]
    if fault == 'no_recommendation':
        for row in rows: row['labels'] = [s for s in row['labels'] if s != '推薦']
    elif fault == 'two_recommendations':
        for row in rows:
            if '推薦' not in row['labels']: row['labels'].append('推薦')
    elif fault == 'wrong_tree':
        for row in rows: row['labels'] = ['錯誤樹木']
    elif fault == 'wrong_item': native['item_name'] = '原木'
    elif fault == 'disabled':
        for row in rows: row['usable'] = False
    calls = []
    def resolve(frame):
        value = copy.deepcopy(native)
        calls.append(True)
        if fault == 'changed' and len(calls) > 1: value['identity'][0] += 1
        return NS(node='obtain_method:高級原木', stack_ready=True,
                  stack_sampled_ts=time.time(), mmml_view=value)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('pixels used'))
    clicks, issued = [], []
    result = obtain_gather.execute_obtain_gather(mat='高級原木', obtain_open=True,
        grab=lambda: np.zeros((1440, 1920, 3), np.uint8), resolve=resolve,
        do_click=lambda x,y: clicks.append((x,y)) or True,
        defer_completion=True, on_action_issued=lambda: issued.append(True))
    if not fault:
        assert clicks == [(1450, 344)] and issued == [True] and result.status == 'action_pending'
    else:
        assert not clicks and not issued and not result.action_issued


@pytest.mark.parametrize('already_open', [False, True])
@pytest.mark.parametrize('fixture,mat,source', [('tea', '茶葉', '茶樹'), ('milk', '牛奶', '乳牛'),
    ('egg', '雞蛋', '巢穴'),
    ('white_beetle', '白霜金龜子', '冰冷的光群'), ('ghost', '幽靈螢火蟲', '寧靜的光群'),
    ('sunset', '夕陽蝴蝶', '溫暖的光群'), ('moth', '落葉蛾', '荒蕪的昆蟲群')])
def test_captured_resource_works_from_recipe_or_inventory(monkeypatch, already_open, fixture, mat, source):
    capture_date = '20261209' if fixture == 'egg' else '20261207'
    native = json.loads((Path(__file__).parent / f'fixtures/mmml_controls/{fixture}_obtain_source_{capture_date}.json').read_text('utf8'))['native']
    assert native['item_name'] == mat and any(source in row['labels'] for row in native['button_rows'])
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **k: ExecuteResult(True, 'at_node'))
    clicks = []
    result = obtain_gather.execute_obtain_gather(mat=mat, obtain_open=already_open,
        grab=lambda: np.zeros((1440, 1920, 3), np.uint8),
        resolve=lambda frame: NS(node='obtain_method:' + mat, stack_ready=True,
            stack_sampled_ts=time.time(), mmml_view=copy.deepcopy(native)),
        do_click=lambda x,y: clicks.append((x,y)) or True, defer_completion=True)
    assert clicks == [(1450,344)] and result.status == 'action_pending'


def test_reentry_reuses_current_verified_obtain_instead_of_returning_to_recipe(monkeypatch):
    native = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/tea_obtain_source_20261207.json').read_text('utf8'))['native']
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **k: pytest.fail('replayed recipe navigation'))
    clicks = []
    result = obtain_gather.execute_obtain_gather(mat='茶葉',
        grab=lambda: np.zeros((1440,1920,3), np.uint8),
        resolve=lambda frame: NS(node='obtain_method:茶葉', stack_ready=True,
            stack_sampled_ts=time.time(), mmml_view=copy.deepcopy(native)),
        do_click=lambda x,y: clicks.append((x,y)) or True, defer_completion=True)
    assert clicks == [(1450,344)] and result.action_issued


@pytest.mark.parametrize('fault', ['stale', 'unready', 'wrong_item', 'missing_native'])
def test_reentry_cannot_reuse_unverified_obtain(monkeypatch, fault):
    native = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/tea_obtain_source_20261207.json').read_text('utf8'))['native']
    if fault == 'wrong_item': native['item_name'] = '牛奶'
    if fault == 'missing_native': native = None
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **k: ExecuteResult(False, 'fixture_stop'))
    result = obtain_gather.execute_obtain_gather(mat='茶葉',
        grab=lambda: np.zeros((1440,1920,3), np.uint8),
        resolve=lambda frame: NS(node='obtain_method:茶葉', stack_ready=fault != 'unready',
            stack_sampled_ts=time.time() - (5 if fault == 'stale' else 0), mmml_view=native),
        do_click=lambda *a: pytest.fail('unverified source clicked'))
    assert result.status == 'fixture_stop' and not result.action_issued


def test_source_pair_waits_readonly_for_transient_missing_fact(monkeypatch):
    native = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/tea_obtain_source_20261207.json').read_text('utf8'))['native']
    count = [0]
    def resolve(frame):
        count[0] += 1
        pending = 1 < count[0] < 5
        return NS(node='unknown' if pending else 'obtain_method:茶葉', stack_ready=not pending,
                  stack_sampled_ts=time.time(), mmml_view=None if pending else copy.deepcopy(native))
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    clicks = []
    result = obtain_gather.execute_obtain_gather(mat='茶葉', obtain_open=True,
        grab=lambda: np.zeros((1440,1920,3), np.uint8), resolve=resolve,
        do_click=lambda x,y: clicks.append((x,y)) or True, defer_completion=True,
        sleep_fn=lambda _: None)
    assert clicks == [(1450,344)] and result.action_issued and count[0] == 5


@pytest.mark.parametrize('fault', ['missing', 'disabled'])
@pytest.mark.parametrize('fixture,mat,source', [('white_beetle', '白霜金龜子', '冰冷的光群'),
    ('ghost', '幽靈螢火蟲', '寧靜的光群'), ('sunset', '夕陽蝴蝶', '溫暖的光群'),
    ('moth', '落葉蛾', '荒蕪的昆蟲群')])
def test_registered_insects_never_use_quest_loot_as_a_gather_source(monkeypatch, fault, fixture, mat, source):
    native = json.loads((Path(__file__).parent / f'fixtures/mmml_controls/{fixture}_obtain_source_20261207.json').read_text('utf8'))['native']
    if fault == 'missing':
        native['button_rows'] = [r for r in native['button_rows'] if source not in r['labels']]
    else:
        for row in native['button_rows']:
            if source in row['labels']: row['usable'] = False
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    result = obtain_gather.execute_obtain_gather(mat=mat, obtain_open=True,
        grab=lambda: np.zeros((1440,1920,3), np.uint8),
        resolve=lambda frame: NS(node='obtain_method:' + mat, stack_ready=True,
            stack_sampled_ts=time.time(), mmml_view=copy.deepcopy(native)),
        do_click=lambda *a: pytest.fail('quest loot clicked'))
    assert result.status == 'gather_source_missing' and not result.action_issued


@pytest.mark.parametrize('case', ['transient', 'persistent', 'pause'])
def test_first_obtain_page_read_is_bounded_before_source_pair(monkeypatch, case):
    native = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/tea_obtain_source_20261207.json').read_text('utf8'))['native']
    count = [0]
    def resolve(frame):
        count[0] += 1
        ready = case == 'transient' and count[0] >= 4
        return NS(node='obtain_method:茶葉' if ready else 'unknown', stack_ready=ready,
            stack_sampled_ts=time.time(), mmml_view=copy.deepcopy(native) if ready else None)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: case == 'pause' and count[0] >= 3)
    clicks, sleeps = [], []
    result = obtain_gather.execute_obtain_gather(mat='茶葉', obtain_open=True,
        grab=lambda: np.zeros((1440,1920,3), np.uint8), resolve=resolve,
        do_click=lambda x,y: clicks.append((x,y)) or True, defer_completion=True,
        sleep_fn=lambda s: sleeps.append(s))
    if case == 'transient':
        assert clicks == [(1450,344)] and count[0] == 5 and result.action_issued
    else:
        assert not clicks and not result.action_issued
        assert result.status == ('cancel' if case == 'pause' else 'need_verify')
        assert count[0] == (3 if case == 'pause' else 20) and sum(sleeps) <= 2.1
