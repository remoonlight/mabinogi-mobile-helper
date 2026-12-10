from mm_assist.life_plan.planner import group_plan_actions
from mm_assist.life_plan.types import PlanItem


def test_ten_adjacent_plans_group_without_crossing_dependencies():
    specs = [
        ("repair", None, ""),
        ("claim", "wood", ""),
        ("feed", "wood", "a"), ("feed", "wood", "b"), ("feed", "wood", "a"),
        ("feed", "metal", "c"),
        ("gather", None, "x"), ("gather", None, "y"), ("gather", None, "x"),
        ("gather", None, "y"),
    ]
    original = [PlanItem(f"p{i}", k, item, facility=fac, recipe=item,
        gather_mode="process_mat" if k == "gather" else None)
        for i, (k, fac, item) in enumerate(specs)]
    after = group_plan_actions(original)
    assert [p.recipe for p in after] == ["", "", "a", "a", "b", "c", "x", "x", "y", "y"]
    assert [p.id for p in after] == [p.id for p in original]
    assert group_plan_actions(after) == after


def test_no_crossing_repair_or_skill_boundary():
    def gather(i, item, mode="process_mat"):
        return PlanItem(f"p{i}", "gather", item, recipe=item, gather_mode=mode)
    plans = [gather(1, "x"), gather(2, "y"), PlanItem("p3", "repair", "repair"),
             gather(4, "x"), gather(5, "y", "skill"), gather(6, "x")]
    plans += [PlanItem('p7','repair','repair a',recipe='a'),
              PlanItem('p8','repair','repair b',recipe='b'),
              PlanItem('p9','repair','repair a',recipe='a')]
    assert group_plan_actions(plans) == plans

