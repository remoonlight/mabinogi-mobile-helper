from dataclasses import replace

import pytest

from mm_assist.life_plan import controller, planner
from mm_assist.life_plan.types import LifeSnapshot, ToolDurability


def stock(**extra):
    return dict(planner.necessary_desired({}), 合金鋼錠=0, 銅礦石=100000, 煤炭=100000, **extra)


@pytest.fixture(autouse=True)
def isolated():
    controller.reset_controller_for_tests()
    yield
    controller.reset_controller_for_tests()


@pytest.mark.parametrize('amount,expected', [(20, 10), (50, 7), (80, 5)])
def test_current_yield_limits_supply_to_shortage_without_funding_feeds(amount, expected):
    snap = LifeSnapshot(ok=True, items=stock())
    plan = planner.plan_life(snap, gather_yields={'鐵礦石': amount})
    assert len(plan) == 10
    assert all(p.kind == 'gather' for p in plan)
    assert all(p.recipe == '鐵礦石' and p.gather_mode == 'process_mat' for p in plan[:expected])
    assert all(p.gather_mode == 'skill' for p in plan[expected:])
    assert [p.id for p in plan] == [f'p{i}' for i in range(1, 11)]
    assert all(f'按{amount}/次' in p.reason for p in plan[:expected])


def test_unknown_tool_yield_keeps_ten_gathers_without_assumed_inventory():
    plan = planner.plan_life(LifeSnapshot(ok=True, items=stock()))
    assert len(plan) == 10
    assert all(p.kind == 'gather' and p.recipe == '鐵礦石' for p in plan)
    assert all('按' not in p.reason for p in plan)


def test_batch_net_gain_calibrates_upgraded_tool_and_recalculates(monkeypatch):
    state = controller.start_life(snapshot=LifeSnapshot(ok=True, items=stock(), taken_at=1000), now=1000)
    assert len(state.queue) == 10
    for item in list(state.queue):
        controller.acknowledge_done(item.id, now=1001)
    fresh = LifeSnapshot(ok=True, items=stock(鐵礦石=40), taken_at=1002)
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: fresh)
    state = controller.tick_facility_progress(now=1002)
    assert state.gather_yields['鐵礦石'] == 4
    assert sum(p.kind == 'feed' for p in state.queue) == 4
    assert sum(p.gather_mode == 'process_mat' for p in state.queue) == 6
    for item in list(state.queue):
        controller.acknowledge_done(item.id, now=1003)
    fresh = LifeSnapshot(ok=True, items=stock(鐵礦石=80), taken_at=1004)
    state = controller.tick_facility_progress(now=1004)
    assert state.gather_yields['鐵礦石'] == pytest.approx(80 / 6)
    assert sum(p.kind == 'feed' for p in state.queue) == 5
    assert all(p.kind=='feed' for p in state.queue[:5])
    assert all(p.kind=='gather' and p.recipe=='鐵礦石' and p.gather_mode=='process_mat'
               for p in state.queue[5:])


def test_unknown_or_failed_refresh_keeps_original_measurement_baseline(monkeypatch):
    state = controller.start_life(snapshot=LifeSnapshot(ok=True, items=stock(), taken_at=1000), now=1000)
    for item in list(state.queue):
        controller.acknowledge_done(item.id, now=1001)
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: LifeSnapshot(ok=False, error='mem_error', taken_at=1002))
    state = controller.tick_facility_progress(now=1002)
    assert not state.gather_yields
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: LifeSnapshot(ok=True, items=stock(鐵礦石=750), taken_at=1603))
    state = controller.tick_facility_progress(now=1603)
    assert state.gather_yields['鐵礦石'] == 75


def test_skipped_gather_does_not_become_measured_yield(monkeypatch):
    state = controller.start_life(snapshot=LifeSnapshot(ok=True, items=stock(), taken_at=1000), now=1000)
    monkeypatch.setattr('mm_assist.life_plan.anomalies.log_life_anomaly', lambda **kw: None)
    controller.skip_current(reason='failed')
    for item in controller.get_controller().queue:
        controller.acknowledge_done(item.id, now=1001)
    fresh = LifeSnapshot(ok=True, items=stock(鐵礦石=80), taken_at=2000000000)
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: fresh)
    state = controller.tick_facility_progress(now=2000000000)
    assert state.snapshot.taken_at == 2000000000
    assert not state.gather_yields


def test_pause_keeps_batch_and_new_start_clears_tool_estimate(monkeypatch):
    snap = LifeSnapshot(ok=True, items=stock(), taken_at=1000)
    state = controller.start_life(snapshot=snap, now=1000)
    for item in list(state.queue):
        controller.acknowledge_done(item.id, now=1001)
    controller.pause_life()
    reads = []
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: reads.append(1) or replace(snap, items=stock(鐵礦石=800), taken_at=1003))
    assert not controller.tick_facility_progress(now=1002).gather_yields
    assert not reads
    controller.resume_life(now=1003)
    state = controller.tick_facility_progress(now=1003)
    assert state.gather_yields['鐵礦石'] == 80
    state = controller.start_life(snapshot=replace(snap, taken_at=1004), now=1004)
    assert not state.gather_yields
    assert len(state.queue) == 10


def test_tool_change_discards_previous_tool_yield(monkeypatch):
    snap = LifeSnapshot(ok=True, items=stock(), tools=(ToolDurability('採礦工具', 30, 30),), taken_at=1000)
    state = controller.start_life(snapshot=snap, now=1000)
    controller._STATE.gather_yields['鐵礦石'] = 40
    for item in list(state.queue):
        controller.acknowledge_done(item.id, now=1001)
    fresh = replace(snap, items=stock(鐵礦石=80), tools=(ToolDurability('高級採礦工具', 50, 50),), taken_at=1002)
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: fresh)
    state = controller.tick_facility_progress(now=1002)
    assert state.snapshot.tools == fresh.tools
    assert not state.gather_yields


@pytest.mark.parametrize('amount', [0, -1, float('nan'), float('inf')])
def test_invalid_estimate_keeps_ten_gathers_without_assumed_inventory(amount):
    plan = planner.plan_life(LifeSnapshot(ok=True, items=stock()), gather_yields={'鐵礦石': amount})
    assert len(plan) == 10
    assert all(p.kind == 'gather' and p.recipe == '鐵礦石' and '按' not in p.reason for p in plan)


def test_stale_snapshot_does_not_consume_pending_measurement():
    before = LifeSnapshot(ok=True, items=stock(), taken_at=1000)
    state = controller.LifeController(gather_baseline=before, gather_completed={'鐵礦石': 1}, refresh_after=1002)
    controller._update_gather_yields(state, replace(before, items=stock(鐵礦石=80), taken_at=1001))
    assert not state.gather_yields
    assert state.gather_completed == {'鐵礦石': 1}
    controller._update_gather_yields(state, replace(before, items=stock(鐵礦石=80), taken_at=1003))
    assert state.gather_yields == {'鐵礦石': 80}


def test_same_skill_byproducts_do_not_mix_two_material_yields():
    before = LifeSnapshot(ok=True, items=stock(), taken_at=1000)
    state = controller.LifeController(gather_baseline=before, gather_completed={'高級原木': 1, '樹液': 1})
    controller._update_gather_yields(state, replace(before, items=stock(高級原木=80, 樹液=40), taken_at=1002))
    assert not state.gather_yields


def test_no_gain_removes_previous_estimate():
    before = LifeSnapshot(ok=True, items=stock(), taken_at=1000)
    state = controller.LifeController(gather_baseline=before, gather_completed={'鐵礦石': 1},
                                      gather_yields={'鐵礦石': 40})
    controller._update_gather_yields(state, replace(before, taken_at=1002))
    assert not state.gather_yields


def test_controller_view_keeps_yield_state_separate():
    state = controller.LifeController(gather_yields={'鐵礦石': 40}, gather_completed={'鐵礦石': 1}, gather_spent={'鐵礦石': 10},
                                      gather_unusable={'羊毛'})
    view = state.view()
    view.gather_yields.clear()
    view.gather_completed.clear()
    view.gather_spent.clear()
    view.gather_unusable.clear()
    assert state.gather_yields == {'鐵礦石': 40}
    assert state.gather_completed == {'鐵礦石': 1}
    assert state.gather_spent == {'鐵礦石': 10}
    assert state.gather_unusable == {'羊毛'}


def test_early_scan_keeps_spending_until_gather_measurement(monkeypatch):
    before = LifeSnapshot(ok=True, items=stock(鐵礦石=40), taken_at=1000)
    state = controller.start_life(snapshot=before, now=1000)
    for item in list(state.queue):
        controller.acknowledge_done(item.id, now=1003 if item.kind == 'gather' else 1001)
    fresh = replace(before, items=stock(鐵礦石=0), taken_at=1002)
    monkeypatch.setattr(controller, 'take_snapshot', lambda **kw: fresh)
    state = controller.tick_facility_progress(now=1004)
    assert not state.gather_yields and not state.queue
    fresh = replace(before, items=stock(鐵礦石=480), taken_at=1605)
    state = controller.tick_facility_progress(now=1605)
    assert state.gather_yields == {'鐵礦石': 80}
