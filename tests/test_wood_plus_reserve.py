import pytest

from mm_assist.life_plan.bar_ui import format_need_items
from mm_assist.life_plan.elixir_reserve import FOOD_GOALS
from mm_assist.life_plan.planner import necessary_desired, plan_life
from mm_assist.life_plan.recipes import display_need_totals
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot


def _stock(wood_plus):
    return {"合金鋼錠": 100, "高級木材": 100, "高級布料": 100,
            "高級混合強化秘藥(山崩)": 40, "卓越繃帶": 100, "木材+": wood_plus,
            "木材": 30, "樹液": 40, **FOOD_GOALS}


@pytest.mark.parametrize("wood_plus", [0, 297, 300])
def test_finished_goals_do_not_display_or_replenish_wood_plus(wood_plus):
    have = _stock(wood_plus)
    desired = necessary_desired(have)
    assert "木材+" not in desired
    assert not any(row[0] == "木材+" for row in display_need_totals(have, desired))
    assert "木材+ " not in format_need_items(status=True, have=have)
    plan = plan_life(LifeSnapshot(ok=True, items=have))
    assert not any(p.kind == "feed" or p.gather_mode == "process_mat" for p in plan)


def test_pending_wood_plus_output_satisfies_high_grade_wood_material_demand():
    have = {**_stock(0), "高級木材": 97, "高級原木": 15}
    plan = plan_life(LifeSnapshot(
        ok=True, items=have, facilities={"wood": (QueueSlot("木材+", False),)}))
    assert not any(p.kind == "feed" for p in plan)


def test_wood_plus_demand_only_covers_high_grade_wood_materials():
    have = _stock(0)
    have["高級木材"] = 0
    rows = display_need_totals(have, necessary_desired(have))
    assert [row for row in rows if row[0] == "木材+"] == [("木材+", 0, 102)]
    assert "木材+ 0/102" in format_need_items(status=True, have=have)


def test_high_grade_wood_shortage_still_schedules_wood_plus_processing():
    have = {**_stock(0), "高級木材": 97, "高級原木": 15}
    plan = plan_life(LifeSnapshot(ok=True, items=have))
    assert [p.recipe for p in plan if p.kind == "feed"] == ["木材+"]
