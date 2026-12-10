from dataclasses import replace

import pytest

from mm_assist.life_plan import controller, execute, bar_ui
from mm_assist.life_plan.types import LifeSnapshot, PlanItem, ExecuteResult
from mm_assist.life_execute import inventory_gather, menu_gather, skill_nearby, ui_act
from test_need_items_completed_stock import reserves


POTATO = PlanItem('p1', 'gather', '采集 馬鈴薯', recipe='馬鈴薯', skill='鋤地',
                  detail='馬鈴薯', gather_mode='process_mat')


@pytest.fixture(autouse=True)
def reset():
    controller.reset_controller_for_tests()
    yield
    controller.reset_controller_for_tests()


def install_routes(monkeypatch):
    calls = []
    monkeypatch.setattr(execute, 'pump_aborted', lambda: False)
    def gather(*a, **k):
        calls.append(k)
        return ExecuteResult(True, 'gather_pending', action_issued=True)
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', gather)
    monkeypatch.setattr(menu_gather, 'execute_menu_gather', gather)
    monkeypatch.setattr(skill_nearby, 'execute_skill_nearby', gather)
    return calls


@pytest.mark.parametrize('amount,skipped', [(71, False), (72, True), (168, True)])
def test_fresh_bag_boundary_overrides_old_batch_stock_without_any_new_input(monkeypatch, amount, skipped):
    calls = install_routes(monkeypatch)
    old = LifeSnapshot(ok=True, items=reserves(咖哩飯=1, 南瓜湯=0, 馬鈴薯=0))
    stock = {**old.items, '馬鈴薯': amount}
    result = execute.try_execute(POTATO, items=old.items, planning_snapshot=old, read_items=lambda: stock)
    assert (result.status == 'material_satisfied') is skipped
    assert result.action_issued is (not skipped)
    assert len(calls) == int(not skipped)
    if skipped:
        assert f'当前{amount}，必要用量72' in result.message
    assert old.items['馬鈴薯'] == 0


def test_completed_food_means_no_more_potatoes_even_when_none_in_bag(monkeypatch):
    calls = install_routes(monkeypatch)
    old = LifeSnapshot(ok=True, items=reserves())
    result = execute.try_execute(POTATO, planning_snapshot=old, read_items=lambda: old.items)
    assert result.status == 'material_satisfied' and not result.action_issued and not calls


@pytest.mark.parametrize('stock', [None, {'馬鈴薯': -1}, {'馬鈴薯': 72.0}])
def test_unreadable_inventory_waits_without_claiming_sufficiency(monkeypatch, stock):
    calls = install_routes(monkeypatch)
    result = execute.try_execute(POTATO, planning_snapshot=LifeSnapshot(ok=True), read_items=lambda: stock)
    assert result.status == 'stock_read_wait' and not calls and not result.action_issued


def test_old_warehouse_does_not_suppress_gather_with_fresh_bag_still_short(monkeypatch):
    calls = install_routes(monkeypatch)
    old = LifeSnapshot(ok=True, items=reserves(咖哩飯=1, 南瓜湯=0, 馬鈴薯=71),
                       storage_items={'account': {'馬鈴薯': 9999}, 'character': {}})
    result = execute.try_execute(POTATO, planning_snapshot=old, read_items=lambda: old.items)
    assert result.action_issued and len(calls) == 1


def test_training_is_not_stopped_by_material_reserve_goal(monkeypatch):
    calls = install_routes(monkeypatch)
    item = replace(POTATO, gather_mode='skill')
    result = execute.try_execute(item, planning_snapshot=LifeSnapshot(ok=True, items=reserves()))
    assert result.action_issued and len(calls) == 1


def start_batch(monkeypatch):
    monkeypatch.setattr(controller, 'plan_life', lambda *a, **k:
                        [replace(POTATO, id=f'p{n}') for n in range(1, 11)])
    snap = LifeSnapshot(ok=True, items=reserves(咖哩飯=1, 南瓜湯=0), taken_at=1000)
    return controller.start_life(snapshot=snap, now=1000)


def test_satisfied_entries_finish_batch_without_fake_collection_or_failure(monkeypatch):
    state = start_batch(monkeypatch)
    records = []
    monkeypatch.setattr(controller.execution_records, 'finish', lambda *a: records.append(a))
    for n in range(1, 11):
        state = controller.acknowledge_done(f'p{n}', run_started_at=1000,
                  gather_satisfied=True, result_message='已足量，未采集', now=1000+n)
        assert len(state.queue) == 10-n
        assert not state.gather_completed and not state.gather_unusable and not state.training_counts
        assert not state.skipped_plan_keys
        assert state.refresh_requested is (n == 10)
    assert all(r[2:] == ('skipped', '已足量，未采集') for r in records)


@pytest.mark.parametrize('change', ['paused', 'new_run', 'pending', 'legacy_pending'])
def test_satisfied_result_cannot_remove_paused_or_inflight_work(monkeypatch, change):
    state = start_batch(monkeypatch)
    if change == 'paused':
        controller.pause_life()
    elif change == 'pending':
        controller.wait_action_completion('p1', 1000, ExecuteResult(False, 'action_pending', action_issued=True))
    elif change == 'legacy_pending':
        controller._STATE.gather_pending_id = 'p1'
    after = controller.acknowledge_done('p1', run_started_at=999 if change == 'new_run' else 1000,
                                        gather_satisfied=True)
    assert [p.id for p in after.queue] == [p.id for p in state.queue]


def test_pump_skips_satisfied_entry_without_failure_or_completion_observation(monkeypatch):
    from mm_assist.life_execute import attendance, repair_dialog
    state = start_batch(monkeypatch)
    calls = []
    monkeypatch.setattr(attendance, 'handle_attendance', lambda *a: False)
    monkeypatch.setattr(repair_dialog, 'handle_life_dialog_skip', lambda *a: False)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(bar_ui, '_execution_page_ready', lambda *a: True)
    monkeypatch.setattr(bar_ui, '_INPUT_YIELD', None)
    monkeypatch.setattr(bar_ui, '_UNISSUED_BUSY_KEY', None)
    monkeypatch.setattr(bar_ui, '_RECOVERY_KEY', None)
    def satisfied(fn, item, **kwargs):
        assert kwargs['planning_snapshot'] is state.snapshot
        calls.append(item.id)
        return ExecuteResult(True, 'material_satisfied', '馬鈴薯当前168，必要用量72')
    def forbidden(*a, **k):
        pytest.fail('satisfied material must not count as failed or as a collection')
    monkeypatch.setattr(bar_ui, '_execute_with_recovery', satisfied)
    monkeypatch.setattr(bar_ui, '_finish_pending_action', forbidden)
    monkeypatch.setattr(bar_ui, '_note_fail_and_continue', forbidden)
    bar_ui.pump_life_once.__wrapped__(None, None)
    after = controller.get_controller()
    assert calls == ['p1'] and after.current.id == 'p2' and len(after.queue) == 9
    assert not after.pending_action and not after.gather_completed and not after.gather_unusable
