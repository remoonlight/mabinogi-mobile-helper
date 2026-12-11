from __future__ import annotations

from collections import Counter

from mm_assist.life_plan.recipes import RECIPES
from mm_assist.life_plan.types import LifeSnapshot, PlanItem


def inventory_owner(snap: LifeSnapshot):
    process = snap.evidence.get('process')
    roots = [root for root in snap.evidence.get('roots', ()) if root.get('component') == 'items']
    if not snap.ok or not process or not roots:
        return None
    return process, tuple((root['instance'], tuple(map(tuple, root['links']))) for root in roots)


def verify_task_result(item: PlanItem, before: LifeSnapshot, after: LifeSnapshot) -> bool:
    if (inventory_owner(before) is None or inventory_owner(before) != inventory_owner(after)
            or after.taken_at <= before.taken_at):
        return False
    if item.kind == 'gather':
        return after.items.get(item.recipe, 0) > before.items.get(item.recipe, 0)
    if item.kind == 'repair':
        old = sorted((tool.name, tool.max_durability, tool.durability) for tool in before.tools)
        new = sorted((tool.name, tool.max_durability, tool.durability) for tool in after.tools)
        return (bool(old) and len(old) == len(new)
                and all(a[:2] == b[:2] and b[2] >= a[2] for a, b in zip(old, new))
                and any(b[2] > a[2] for a, b in zip(old, new)))
    facility = item.facility
    if facility not in before.facilities or facility not in after.facilities:
        return False
    old, new = before.facilities[facility], after.facilities[facility]
    if item.kind == 'feed':
        recipe = RECIPES.get(item.recipe)
        if recipe is None or not all(before.items.get(name, 0)-after.items.get(name, 0) == amount
                                     for name, amount in recipe.inputs.items()):
            return False
        key = lambda slot: (slot.recipe, slot.sheet_id, slot.start_ms, slot.end_ms)
        added = Counter(map(key, new)) - Counter(map(key, old))
        return sum(added.values()) == 1 and any(name == item.recipe and sheet > 0 and end > start > 0
                   for name, sheet, start, end in added)
    if item.kind == 'claim':
        complete = [slot for slot in old if slot.done]
        if not complete or sum(slot.done for slot in new) >= len(complete):
            return False
        outputs: Counter[str] = Counter()
        for slot in complete:
            recipe = RECIPES.get(slot.recipe)
            if recipe is None:
                return False
            outputs[recipe.output] += recipe.output_n
        return all(after.items.get(name, 0)-before.items.get(name, 0) >= count
                   for name, count in outputs.items())
    return False


def prepare_task_action(st) -> bool:
    if st.task is None or st.task_prepared_id == st.current.id:
        return True
    from mm_assist.life_plan.controller import set_task_baseline, set_current_action
    from mm_assist.life_plan.snapshot import take_snapshot

    snap = take_snapshot(budget_s=3, include_tools=True)
    if inventory_owner(snap) is None:
        set_current_action('等待读取本次任务的材料、队列与耐久', run_started_at=st.life_started_at)
        return False
    return set_task_baseline(snap, run_started_at=st.life_started_at, item_id=st.current.id)


def finish_task_action(st, item):
    from mm_assist.life_plan.controller import pause_life, set_current_action, start_task_verification
    from mm_assist.life_plan.snapshot import take_snapshot
    import time

    before = st.task_before
    if before is None or st.task_prepared_id != item.id:
        pause_life(run_started_at=st.life_started_at, item_id=item.id, reason='缺少任务动作前的独立读数')
        return None
    started_at = start_task_verification(run_started_at=st.life_started_at, item_id=item.id)
    if not started_at:
        return None
    after = take_snapshot(budget_s=3, include_tools=True)
    if verify_task_result(item, before, after):
        return after
    if inventory_owner(after) is not None and inventory_owner(before) != inventory_owner(after):
        reason = '库存归属已变化，保留已发动作并暂停'
    elif time.time()-started_at > 180:
        reason = '任务业务结果未确认，保留已发动作并暂停'
    else:
        set_current_action('等待材料、队列或耐久的独立变化；不重发动作', run_started_at=st.life_started_at)
        return None
    pause_life(run_started_at=st.life_started_at, item_id=item.id, reason=reason)
    return None
