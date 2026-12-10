from mm_assist.perception.item_sense import items_for_skill, scroll_plan_for_item



def test_scroll_plan_down_for_later_item():
    catalog = items_for_skill("herb")
    visible = list(catalog[:2])
    target = catalog[5]
    plan = scroll_plan_for_item("herb", target, visible)
    assert plan.get("direction") == "down"
    assert int(plan.get("needs_scroll") or 0) > 0


def test_scroll_plan_forbidden_up():
    catalog = items_for_skill("woodcut")
    visible = [catalog[-1]]
    plan = scroll_plan_for_item("woodcut", catalog[0], visible)
    assert plan.get("error") == "scroll_up_forbidden"
