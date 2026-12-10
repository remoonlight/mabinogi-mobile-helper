"""Both insect reserves use observed obtain-method entries, not guessed groups."""
from mm_assist.life_plan import planner, execute
from mm_assist.life_plan.acquisition import acquisition_plan
from mm_assist.life_plan.types import LifeSnapshot


def thirty_remaining():
    have = {'高級混合強化秘藥(山崩)': 10}
    return {**planner.necessary_desired(have), **have}


def test_insects_are_targeted_before_training_and_stop_at_reserve():
    for name, got in (('滴答螢火蟲', 11), ('獨角仙', 178)):
        have = {**thirty_remaining(), name: got}
        result = acquisition_plan(have)
        row = next(r for r in result['gather'] if r['name'] == name)
        assert row['skill'] == '昆蟲採集' and row['detail'] == '獲得方法'
        assert row['missing'] == 250 - got
        assert not any(r['name'] == name for r in result['manual_materials'])
        plan = planner.plan_life(LifeSnapshot(ok=True, items=have))
        assert plan[0].recipe == name and plan[0].gather_mode == 'process_mat'
        assert plan[0].detail == '獲得方法'
        assert all(p.gather_mode == 'skill' for p in planner.plan_life(
            LifeSnapshot(ok=True, items=planner.necessary_desired({}))))


def test_insect_plan_dispatch_uses_actual_stock_entry(monkeypatch):
    from mm_assist.life_execute import inventory_gather, menu_gather
    from mm_assist.life_plan.types import ExecuteResult
    seen = []
    monkeypatch.setattr(execute, 'pump_aborted', lambda: False)
    def entry(route):
        def run(*a, **kw):
            seen.append((route, kw['mat'], kw['items'], kw['native_only']))
            return ExecuteResult(True, route)
        return run
    monkeypatch.setattr(menu_gather, 'execute_menu_gather', entry('menu'))
    monkeypatch.setattr(inventory_gather, 'execute_inventory_gather', entry('inventory'))
    for stock in (0, 2):
        for name in ('滴答螢火蟲', '獨角仙'):
            p = planner.plan_life(LifeSnapshot(ok=True, items={**thirty_remaining(), name: stock}))[0]
            assert p.recipe == name and p.gather_mode == 'process_mat'
            result = execute.try_execute(p, items={name: 999}, read_items=lambda: {name: stock})
            assert result.status == ('menu' if stock == 0 else 'inventory')
    assert seen == [(route, name, {name: stock}, True)
        for stock, route in ((0, 'menu'), (2, 'inventory')) for name in ('滴答螢火蟲', '獨角仙')]


def test_each_insect_supply_completion_defers_inventory_read_until_batch_end(monkeypatch):
    from mm_assist.life_plan import controller, recipes
    for name in ('滴答螢火蟲', '獨角仙'):
        monkeypatch.setitem(recipes.GATHER_CLICK_YIELD, name, 40)
    for name in ('滴答螢火蟲', '獨角仙'):
        controller.reset_controller_for_tests()
        state = controller.start_life(snapshot=LifeSnapshot(ok=True,
            items={**thirty_remaining(), name: 0}, taken_at=1000), now=1000)
        assert state.current.recipe == name
        done = controller.acknowledge_done(state.current.id, now=1001)
        assert not done.refresh_requested and not done.replan_requested
        assert done.queue == state.queue[1:] and done.snapshot == state.snapshot
    controller.reset_controller_for_tests()
