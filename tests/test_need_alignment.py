from dataclasses import replace

import pytest

from mm_assist.life_plan import planner, controller, bar_ui, execute, snapshot
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot, ExecuteResult
from mm_assist.life_plan.recipes import RECIPES, GATHER_NODE
from mm_assist.life_execute import inventory_gather, menu_gather
from test_need_items_completed_stock import reserves
from test_gather_satisfied import POTATO


@pytest.mark.parametrize('case', ['mixed_facilities', 'stored_intermediates', 'food'])
def test_every_material_task_quantity_matches_visible_necessary_list(case):
    import re
    from math import ceil
    from test_processing_supply_priority import missing_stock
    stock = missing_stock() if case == 'mixed_facilities' else reserves(咖哩飯=1, 南瓜湯=0, 馬鈴薯=65)
    if case == 'stored_intermediates':
        stock['高級混合強化秘藥(山崩)'] = 15
    snap = LifeSnapshot(ok=True, items=stock, storage_items={
        'account': {'高級連擊強化秘藥': 76, '高級強擊強化秘藥': 93}, 'character': {}})
    text = bar_ui.format_life_needs_block(controller.LifeController(snapshot=snap))
    counts = {m[1]: (int(m[2]), int(m[3])) for line in text.splitlines()
              if (m := re.fullmatch(r'(.+) (\d+)/(\d+).*', line))}
    yields = {'高級原木': 20, '羊毛': 10, '馬鈴薯': 8}
    plan = planner.plan_life(snap, gather_yields=yields)
    for item in plan:
        if item.gather_mode != 'process_mat':
            continue
        got, want = counts[item.recipe]
        assert want > got and item.reason.startswith(f'缺{item.recipe}×{want-got}')
        batch_count = sum(p.gather_mode == 'process_mat' and p.recipe == item.recipe for p in plan)
        yield_n = yields.get(item.recipe, planner.gather_click_yield(item.recipe)) or 1
        assert batch_count <= ceil((want-got) / yield_n)


@pytest.mark.parametrize('missing,yield_n,count', [(1, 8, 1), (9, 8, 2), (2, None, 2)])
def test_material_actions_stop_at_estimated_shortage_then_fill_other_work(missing, yield_n, count):
    stock = {**dict.fromkeys(GATHER_NODE, 100000), **reserves(馬鈴薯=72-missing, 咖哩飯=1, 南瓜湯=0)}
    snap = LifeSnapshot(ok=True, items=stock,
                        facility_slot_caps={})
    plan = planner.plan_life(snap, gather_yields={} if yield_n is None else {'馬鈴薯': yield_n})
    potatoes = [p for p in plan if p.gather_mode == 'process_mat' and p.recipe == '馬鈴薯']
    assert len(potatoes) == count and len(plan) == 10
    assert all(p.reason.startswith(f'缺馬鈴薯×{missing}') for p in potatoes)


@pytest.mark.parametrize('queued', [False, True])
def test_ui_planner_and_pending_feed_credit_share_paid_costs_once(queued):
    rec = RECIPES['光輝結晶']
    snap = LifeSnapshot(ok=True, items=reserves(光輝結晶=196, 魔力藥草=20, 黏土=6, 幽靈螢火蟲=6),
         taken_at=1000, facilities={'medicine': (QueueSlot('光輝結晶', False, start_ms=1000500),)} if queued else {})
    state = controller.LifeController(snapshot=snap, feed_spend={'p0': (1001, rec.inputs)})
    assert controller.pending_feed_counts(state) == ({} if queued else {'光輝結晶': 1})
    available = replace(snap, items=controller.execution_items(state))
    assert planner.projected_items(available, controller.pending_feed_counts(state))['光輝結晶'] == 199
    text = bar_ui.format_life_needs_block(state)
    assert '魔力藥草 10/10' in text and '黏土 3/3' in text
    plan = controller._plan_from_state(state, snap)
    assert sum(p.kind == 'feed' and p.recipe == '光輝結晶' for p in plan) == 1
    assert not any(p.gather_mode == 'process_mat' and p.recipe == '魔力藥草' for p in plan)


@pytest.mark.parametrize('stored,skipped', [(0, False), (72, True)])
def test_production_rechecks_fresh_warehouse_for_same_necessary_goal(monkeypatch, stored, skipped):
    from types import SimpleNamespace as NS
    calls = []
    stock = reserves(咖哩飯=1, 南瓜湯=0, 馬鈴薯=0)
    old = LifeSnapshot(ok=True, items=stock,
                       storage_items={'account': {'馬鈴薯': 9999}, 'character': {}})
    def read(**kwargs):
        assert 'storage_out' in kwargs
        kwargs['storage_out'].update({'account': {'馬鈴薯': stored}, 'character': {}})
        return stock
    monkeypatch.setattr(snapshot, 'refresh_items', read)
    monkeypatch.setattr(execute, 'pump_aborted', lambda: False)
    def gather(*a, **k):
        calls.append(k)
        return ExecuteResult(True, 'gather_pending', action_issued=True)
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', gather)
    monkeypatch.setattr(menu_gather, 'execute_menu_gather', gather)
    result = execute.try_execute(POTATO, win=NS(hwnd=7), planning_snapshot=old)
    assert (result.status == 'material_satisfied') is skipped
    assert len(calls) == int(not skipped)


@pytest.mark.parametrize('change', ['none', 'changed', 'unknown', 'partial', 'empty'])
def test_paired_warehouse_read_publishes_only_same_handle_validated_counts(monkeypatch, change):
    from mm_assist.memory.readers import consumable
    from mm_assist.memory.evidence import ReadEvidence
    calls, closed = [], []
    monkeypatch.setattr(snapshot, 'find_game_pid', lambda: 7)
    monkeypatch.setattr(snapshot, 'open_process', lambda pid: 12)
    monkeypatch.setattr(snapshot, 'close_handle', lambda h: closed.append(h))
    monkeypatch.setattr(snapshot, 'read_identity', lambda h, pid: {'pid': pid})
    monkeypatch.setattr(ReadEvidence, 'recheck', lambda self, h: True)
    monkeypatch.setattr(consumable, 'read_consumable_counts', lambda h,pid,**k: {'馬鈴薯': 1})
    def read(h, pid):
        assert (h, pid) == (12, 7)
        calls.append(1)
        if change == 'unknown':
            return None
        if change == 'partial':
            return {'account': {'馬鈴薯': 72}}
        amount = 0 if change == 'empty' else 72 + int(change == 'changed' and len(calls) == 2)
        return {'account': {'馬鈴薯': amount} if amount else {}, 'character': {}}
    monkeypatch.setattr(snapshot, 'read_storage_counts', read)
    storage = {'old': {'馬鈴薯': 9999}}
    result = snapshot.refresh_items(budget_s=1, storage_out=storage)
    valid = change in {'none','empty'}
    assert (result == {'馬鈴薯': 1}) is valid
    assert storage == ({'account': {} if change == 'empty' else {'馬鈴薯':72}, 'character': {}} if valid else {})
    assert len(calls) == 2 and closed == [12]
