import copy
from dataclasses import replace

import pytest

from mm_assist.life_plan import planner, controller, bar_ui
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot
from test_need_items_completed_stock import reserves


def stored(items, account=None, character=None, **kwargs):
    return LifeSnapshot(ok=True, items=items,
                        storage_items={'account': account or {}, 'character': character or {}}, **kwargs)


def test_stored_mountain_intermediates_remove_mushroom_tasks_and_display_demand():
    items = reserves(**{'高級混合強化秘藥(山崩)': 15, '咻咻蘑菇孢子': 142,
                        '咻咻蘑菇汁液': 5, '紙': 1000, '裝水的瓶子': 1000})
    snap = stored(items, {'高級連擊強化秘藥': 76, '高級強擊強化秘藥': 93})
    old = copy.deepcopy(snap)
    plan = planner.plan_life(snap)
    text = bar_ui.format_life_needs_block(controller.LifeController(snapshot=snap))
    assert plan and all('咻咻' not in p.recipe and '增幅' not in p.recipe for p in plan)
    assert '咻咻' not in text and '增幅' not in text
    assert snap == old


@pytest.mark.parametrize('account,character,bag,missing', [(10, 0, 0, 0), (4, 5, 1, 0), (3, 4, 2, 1)])
def test_both_storage_totals_determine_only_the_remaining_herb_shortage(account, character, bag, missing):
    snap = stored(reserves(魔力藥草=bag, 幽靈螢火蟲=3, 黏土=3),
                  {'魔力藥草': account}, {'魔力藥草': character})
    gathers = [p for p in planner.plan_life(snap) if p.gather_mode == 'process_mat' and p.recipe == '魔力藥草']
    assert bool(gathers) == bool(missing)
    assert all(p.reason.startswith(f'缺魔力藥草×{missing}（') for p in gathers)
    assert controller.execution_items(controller.LifeController(snapshot=snap)).get('魔力藥草', 0) == bag


def test_stored_finished_crystals_and_confirmed_queue_deduct_once():
    snap = stored(reserves(光輝結晶=196), {'光輝結晶': 1},
                  facilities={'medicine': (QueueSlot('光輝結晶', False),)})
    assert planner._virtual_have(replace(snap, items=planner._stock_totals(snap)))['光輝結晶'] == 200
    plan = planner.plan_life(snap)
    assert not any(p.recipe in {'光輝結晶', '魔力藥草', '黏土', '幽靈螢火蟲'} for p in plan)
    assert planner._virtual_have(snap)['光輝結晶'] == 199


def test_stored_raw_materials_are_not_regathered_or_spent_from_storage():
    snap = stored(reserves(合金鋼錠=99, 鋼錠=3), {'銅礦石': 15, '煤炭': 8})
    plan = planner.plan_life(snap)
    assert not any(p.recipe in {'銅礦石', '煤炭', '合金鋼錠'} for p in plan)
    state = controller.LifeController(snapshot=snap)
    assert controller.execution_items(state).get('銅礦石', 0) == 0
    assert controller.execution_items(state).get('煤炭', 0) == 0


def test_partial_stored_raw_materials_reduce_slot_supply_gap():
    snap = stored(reserves(合金鋼錠=99, 鋼錠=3), {'銅礦石': 14, '煤炭': 8})
    plan = planner.plan_life(snap)
    supply = [p for p in plan if p.gather_mode == 'process_mat']
    copper = [p for p in supply if p.recipe == '銅礦石']
    assert len(copper) == 1 and copper[0].reason == '缺銅礦石×1'
    assert not any(p.kind == 'feed' and p.recipe == '合金鋼錠' for p in plan)


@pytest.mark.parametrize('storage', [None, {'account': {'魔力藥草': 9999}}])
def test_unknown_or_partial_warehouse_does_not_suppress_required_gather(storage):
    snap = LifeSnapshot(ok=True, items=reserves(), storage_items=storage)
    assert any(p.recipe == '魔力藥草' and p.gather_mode == 'process_mat' for p in planner.plan_life(snap))


def test_controller_replanning_preserves_warehouse_and_deducts_spent_bag_costs():
    snap = stored(reserves(魔力藥草=8, 幽靈螢火蟲=3, 黏土=3), {'魔力藥草': 2}, taken_at=100)
    state = controller.LifeController(snapshot=snap, seq=20,
                                      feed_spend={'old': (101, {'魔力藥草': 3})})
    plan = controller._plan_from_state(state, snap)
    gathers = [p for p in plan if p.recipe == '魔力藥草' and p.gather_mode == 'process_mat']
    assert gathers and all(p.reason.startswith('缺魔力藥草×3（') for p in gathers)
    assert controller.execution_items(state)['魔力藥草'] == 5
    assert snap.items['魔力藥草'] == 8 and snap.storage_items['account']['魔力藥草'] == 2
