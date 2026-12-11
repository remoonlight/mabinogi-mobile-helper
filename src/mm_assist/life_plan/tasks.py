from __future__ import annotations

from dataclasses import dataclass, replace

from mm_assist.life_plan.recipes import GATHER_NODE, RECIPES, RETIRED_ITEMS
from mm_assist.life_plan.types import (
    FACILITY_ORDER, PLAN_CAP, LifeSnapshot, PlanItem, facility_slot_cap,
)


@dataclass(frozen=True)
class LifeTask:
    mode: str
    material: str = ''
    rounds: int = 0
    recipes: tuple[str, ...] = ()
    auto_claim: bool = True
    auto_feed: bool = True
    auto_gather: bool = False
    auto_repair: bool = True
    foreground: bool = True

    def __post_init__(self):
        if self.mode not in {'gather', 'workbench', 'repair', 'fishing'}:
            raise ValueError('未知生活任务')
        if type(self.rounds) is not int or not 0 <= self.rounds <= 9999:
            raise ValueError('次数须为0～9999，0表示不限')
        if any(type(value) is not bool for value in (
            self.auto_claim, self.auto_feed, self.auto_gather, self.auto_repair, self.foreground,
        )):
            raise ValueError('任务开关须为布尔值')
        if type(self.recipes) is not tuple or len(set(self.recipes)) != len(self.recipes):
            raise ValueError('配方清单格式错误或含重复项')
        if self.mode == 'gather' and (
            not isinstance(self.material, str) or not self.material.strip()
            or len(self.material) > 80 or self.material in RETIRED_ITEMS
        ):
            raise ValueError('请填写有效材料名称')
        if self.mode == 'workbench':
            if not self.auto_claim and not self.auto_feed:
                raise ValueError('请勾选自动领取或自动加工')
            if not self.recipes or any(name not in RECIPES for name in self.recipes):
                raise ValueError('请至少选择一个已登记配方')


def task_finished(task: LifeTask, completed: int, *, snapshot: LifeSnapshot | None = None) -> bool:
    if (task.mode == 'repair' and snapshot is not None and snapshot.ok and snapshot.tools
            and 'tools_unreadable' not in snapshot.error
            and all(tool.max_durability > 0 and tool.durability >= tool.max_durability
                    for tool in snapshot.tools)):
        return True
    return (task.mode == 'repair' and completed >= 1
            or task.mode == 'gather' and task.rounds > 0 and completed >= task.rounds)


def _gather(material: str, reason: str) -> PlanItem:
    skill, detail = GATHER_NODE.get(material, ('', material))
    return PlanItem('', 'gather', f'采集 {material}', recipe=material,
                    skill=skill, detail=detail, gather_mode='task', reason=reason)


def workbench_materials(task: LifeTask, snap: LifeSnapshot) -> dict[str, int]:
    if task.mode != 'workbench' or not task.auto_feed:
        return {}
    required: dict[str, int] = {}
    for facility in FACILITY_ORDER:
        slots = snap.facilities.get(facility)
        capacity = facility_slot_cap(snap.facility_slot_caps, facility)
        if slots is None or capacity is None:
            continue
        room = max(0, capacity - len(slots))
        names = [name for name in task.recipes if RECIPES[name].facility == facility]
        for index in range(room):
            if not names:
                break
            recipe = RECIPES[names[index % len(names)]]
            for material, amount in recipe.inputs.items():
                required[material] = required.get(material, 0) + amount
    return required


def plan_task(task: LifeTask, snap: LifeSnapshot, *, start_id: int = 1,
              completed: int = 0, blocked_facilities=frozenset()) -> list[PlanItem]:
    if not snap.ok or task_finished(task, completed, snapshot=snap):
        return []
    if task.mode == 'fishing':
        return [PlanItem(f'p{start_id}', 'fishing', '自动钓鱼')]
    if 'tools_unreadable' in snap.error:
        return []
    from mm_assist.life_plan.planner import needs_repair

    items: list[PlanItem] = []
    if task.mode == 'repair' or task.auto_repair and needs_repair(snap):
        items.append(PlanItem('', 'repair', '修理全部工具', reason='专项任务工具修理'))
        if task.mode == 'repair':
            return [replace(items[0], id=f'p{start_id}')]
    if task.mode == 'gather':
        remaining = task.rounds - completed if task.rounds else PLAN_CAP
        items.extend(_gather(task.material, '指定材料循环采集')
                     for _ in range(min(remaining, PLAN_CAP - len(items))))
    else:
        selected = {RECIPES[name].facility for name in task.recipes}
        stock = dict(snap.items)
        for facility in FACILITY_ORDER:
            if facility not in selected or facility in blocked_facilities:
                continue
            slots = snap.facilities.get(facility)
            capacity = facility_slot_cap(snap.facility_slot_caps, facility)
            if slots is None or capacity is None:
                continue
            if task.auto_claim and any(slot.done for slot in slots):
                items.append(PlanItem('', 'claim', f'领取 {facility}', facility=facility,
                                      reason='专项工作台完成一格即可领取'))
            if not task.auto_feed:
                continue
            names = [name for name in task.recipes if RECIPES[name].facility == facility]
            for _ in range(max(0, capacity - len(slots))):
                recipe = next((RECIPES[name] for name in names
                    if all(stock.get(mat, 0) >= amount
                           for mat, amount in RECIPES[name].inputs.items())), None)
                if recipe is None:
                    break
                items.append(PlanItem('', 'feed', f'投料 {recipe.output}', facility=facility,
                                      recipe=recipe.output, reason='专项工作台已选配方'))
                for material, amount in recipe.inputs.items():
                    stock[material] = stock.get(material, 0) - amount
                names = names[1:] + names[:1]
        if task.auto_gather and task.auto_feed:
            required = workbench_materials(task, snap)
            materials = [material for material, amount in required.items()
                         if snap.items.get(material, 0) < amount and material in GATHER_NODE]
            items.extend(_gather(material, '专项工作台缺料') for material in materials)
    return [replace(item, id=f'p{start_id + index}')
            for index, item in enumerate(items[:PLAN_CAP])]
