import copy
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute import menu_gather, skill_nearby, ui_act, inventory_gather
from mm_assist.life_plan import controller, execute
from mm_assist.life_plan.types import ExecuteResult, PlanItem


@pytest.mark.parametrize('mat,stock', [(mat,stock) for mat in ('鐵礦石','樹液','茶葉','牛奶','幽靈螢火蟲') for stock in (0,2) if stock==0 or mat=='鐵礦石'])
def test_actual_inventory_count_selects_menu_or_backpack(monkeypatch, mat, stock):
    seen = []
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(menu_gather, 'execute_menu_gather', lambda *a, **kw:
        seen.append(('menu', kw)) or ExecuteResult(True, 'menu'))
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', lambda *a, **kw:
        seen.append(('bag', kw)) or ExecuteResult(True, 'bag'))
    item = PlanItem('p1', 'gather', '采集', recipe=mat, gather_mode='process_mat')
    result = execute.try_execute(item, items={mat: 100}, read_items=lambda: {mat: stock})
    assert result.status == ('menu' if stock == 0 else 'bag')
    assert len(seen) == 1 and seen[0][1]['mat'] == mat and seen[0][1]['items'] == {mat: stock}


def menu(monkeypatch, rows, *, fault=''):
    controller.reset_controller_for_tests()
    state = {'sid': '', 'reads': 0}
    navigation, gathered = [], []
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    def prepare(target, **kwargs):
        assert target.page == 'gather_skill' and kwargs['native_only']
        state['sid'] = target.skill_id;navigation.append(state['sid'])
        if fault == 'pause':controller.pause_life()
        return ExecuteResult(True, 'at_node')
    monkeypatch.setattr(ui_act, 'prepare_to', prepare)
    def resolve(frame):
        state['reads'] += 1
        native = {'profile': 'skill', 'skill_id': state['sid'], 'identity': [65536],
                  'models': list(rows.get(state['sid'], []))}
        if fault == 'changed' and state['reads'] % 2 == 0:native['identity'] = [65537]
        if fault == 'wrong_skill':native['skill_id'] = 'fish'
        return NS(node='gather_skill:' + state['sid'], mmml_view=copy.deepcopy(native),
                  stack_ready=fault!='unready', stack_sampled_ts=time.time()-(10 if fault=='stale' else 0))
    def gather(*args, **kwargs):
        gathered.append(kwargs)
        return ExecuteResult(True, 'action_pending', action_issued=True)
    monkeypatch.setattr(skill_nearby, 'execute_skill_nearby', gather)
    return navigation, gathered, {'grab': lambda: np.zeros((1440, 1920, 3), np.uint8),
        'do_click': lambda *a: pytest.fail('unexpected direct click'), 'resolve': resolve}


def test_known_mine_target_uses_original_skill_executor_once(monkeypatch):
    nav, gathered, options = menu(monkeypatch, {'mine': ['鐵礦脈', '煤炭礦脈']})
    result = menu_gather.execute_menu_gather(mat='鐵礦石', skill='採礦', detail='鐵礦脈', **options)
    assert result.action_issued and nav == ['mine'] and len(gathered) == 1
    assert gathered[0]['item_name'] == '鐵礦脈' and gathered[0]['output'] == '鐵礦石'
    assert gathered[0]['native_only']


def test_unregistered_category_checks_native_menu_models_for_verified_source(monkeypatch):
    nav, gathered, options = menu(monkeypatch, {'hoe': ['乳牛']})
    result = menu_gather.execute_menu_gather(mat='牛奶', skill='加工详情', detail='牛奶', **options)
    assert result.action_issued and nav[-1] == 'hoe' and len(nav) == len(set(nav))
    assert len(gathered) == 1 and gathered[0]['item_name'] == '乳牛' and gathered[0]['output'] == '牛奶'


def test_zero_sap_uses_registered_tree_source_without_processing_recipe(monkeypatch):
    nav, gathered, options = menu(monkeypatch, {'woodcut': ['樹木']})
    result = menu_gather.execute_menu_gather(mat='樹液', skill='加工详情', detail='樹液', **options)
    assert result.action_issued and nav == ['daily', 'woodcut']
    assert gathered[0]['item_name'] == '樹木' and gathered[0]['output'] == '樹液'


@pytest.mark.parametrize('fault', ['stale', 'unready', 'changed', 'wrong_skill', 'pause', 'missing'])
def test_unknown_or_unstable_menu_never_dispatches_gather(monkeypatch, fault):
    nav, gathered, options = menu(monkeypatch, {} if fault=='missing' else {'mine': ['鐵礦脈']}, fault=fault)
    result = menu_gather.execute_menu_gather(mat='鐵礦石', skill='採礦', detail='鐵礦脈', **options)
    assert not result.ok and not result.action_issued and not gathered
    assert nav == ['mine']
