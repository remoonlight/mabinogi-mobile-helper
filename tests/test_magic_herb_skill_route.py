from dataclasses import replace

import pytest

from mm_assist.life_execute import inventory_gather, menu_gather, obtain_gather, skill_nearby, ui_act
from mm_assist.life_plan import controller, execute, planner, recipes
from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS, FOOD_GOALS, MOUNTAIN_NAME
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot, PlanItem
from test_zero_stock_menu_gather import menu


@pytest.mark.parametrize('stock', [0, 5])
def test_magic_herb_always_uses_current_herb_skill_list(monkeypatch, stock):
    nav, gathered, options = menu(monkeypatch, {'herb': ['血紅藥草', '魔力藥草']})
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather',
                        lambda *a, **k: pytest.fail('magic herb entered backpack'))
    monkeypatch.setattr(obtain_gather, 'execute_obtain_gather',
                        lambda *a, **k: pytest.fail('magic herb entered recipe source'))
    item = PlanItem('p1', 'gather', '采集 魔力藥草', recipe='魔力藥草',
                    skill='加工详情', detail='獲得方法', gather_mode='process_mat')
    result = execute.try_execute(item, items={'魔力藥草': stock}, **options)
    assert result.action_issued and nav == ['herb'] and len(gathered) == 1
    assert gathered[0]['skill_id'] == 'herb' and gathered[0]['item_name'] == '魔力藥草'
    assert gathered[0]['output'] == '魔力藥草' and gathered[0]['native_only']
    assert gathered[0]['items'] == {'魔力藥草': stock}


def test_absent_magic_herb_does_not_use_a_similar_herb_or_recipe(monkeypatch):
    nav, gathered, options = menu(monkeypatch, {'herb': ['藥草', '血紅藥草']})
    monkeypatch.setattr(obtain_gather, 'execute_obtain_gather',
                        lambda *a, **k: pytest.fail('unconfirmed recipe fallback'))
    result = menu_gather.execute_menu_gather(mat='魔力藥草', skill='採礦', detail='藥草', **options)
    assert nav == ['herb'] and not gathered
    assert result.status == 'gather_source_missing' and not result.action_issued
    assert '魔力藥草' not in recipes.PROCESS_GATHER_SOURCES


def test_unreadable_magic_herb_stock_still_waits_without_navigation(monkeypatch):
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(menu_gather, 'execute_menu_gather',
                        lambda *a, **k: pytest.fail('unknown inventory dispatched navigation'))
    item = PlanItem('p1', 'gather', '采集 魔力藥草', recipe='魔力藥草', gather_mode='process_mat')
    assert execute.try_execute(item, read_items=lambda: None).status == 'stock_read_wait'


def test_observing_issued_magic_herb_action_never_reopens_menu(monkeypatch):
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(menu_gather, 'execute_menu_gather', lambda *a, **k: pytest.fail('replayed menu'))
    seen = []
    monkeypatch.setattr(skill_nearby, 'execute_skill_nearby', lambda *a, **k:
                        seen.append(k) or ExecuteResult(True, 'observed'))
    item = PlanItem('p1', 'gather', '采集 魔力藥草', recipe='魔力藥草', gather_mode='process_mat')
    assert execute.try_execute(item, observe_only=True, already_started=True).status == 'observed'
    assert len(seen) == 1 and seen[0]['observe_only'] and seen[0]['already_started']
    assert seen[0]['skill_id'] == 'herb' and seen[0]['item_name'] == '魔力藥草'
    assert seen[0]['native_only']


def stock(crystals):
    return {**dict.fromkeys(recipes.GATHER_NODE, 100000),
            '合金鋼錠': 100, '高級木材': 100, '高級布料': 100,
            MOUNTAIN_NAME: 40, '卓越繃帶': 0, **FOOD_GOALS,
            '高級布料+': 102, '傷痕花粉末': 120,
            **dict.fromkeys(CRYSTAL_VARIANTS, 201), '光輝結晶': crystals, '魔力藥草': 0}


@pytest.mark.parametrize('crystals,measured,expected', [(0, None, 10), (195, None, 3), (195, 20, 1)])
def test_magic_herb_supply_respects_shortage_and_uses_measured_yield(crystals, measured, expected):
    items = stock(crystals)
    plan = planner.plan_life(LifeSnapshot(ok=True, items=items, facility_slot_caps={}),
                            gather_yields={} if measured is None else {'魔力藥草': measured})
    assert len(plan) == 10
    assert all(p.recipe == '魔力藥草' and p.gather_mode == 'process_mat' for p in plan[:expected])
    assert all(p.gather_mode == 'skill' for p in plan[expected:])
    assert all(f'按{8 if measured is None else measured:g}/次' in p.reason for p in plan[:expected])
    assert recipes.gather_click_yield('魔力藥草') == 8
    assert items['魔力藥草'] == 0 and all(p.kind == 'gather' for p in plan)


def test_ten_completed_actions_calibrate_from_real_net_gain():
    before = LifeSnapshot(ok=True, items=stock(0), taken_at=1000)
    state = controller.LifeController(gather_baseline=before, gather_completed={'魔力藥草': 10})
    after = replace(before, items={**before.items, '魔力藥草': 100}, taken_at=1001)
    controller._update_gather_yields(state, after)
    assert state.gather_yields['魔力藥草'] == 10
