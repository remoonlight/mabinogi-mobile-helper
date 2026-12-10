"""纯函数计划器：最多 10 条，不含窗口/键鼠。"""

from __future__ import annotations

from dataclasses import replace
from itertools import groupby
from math import ceil, isfinite

from mm_assist.life_plan.recipes import CHAIN_RAWS, FEED_ORDER, GATHER_NODE, gather_click_yield, RECIPES, LEGACY_QUEUE_OUTPUTS, SKILL_GATHER, LIFE_TRAINING_GATHER, LIFE_TRAINING_LEVEL_CAPS, TRAINING_UPGRADES, WIRED_GATHER_DETAILS, material_recipes, can_afford, batches_for
from mm_assist.life_plan import recipes as recipe_registry
from mm_assist.life_plan.types import CLAIM_DONE_MIN, CYCLE_SIZES, DURABILITY_REPAIR_BELOW, FACILITY_ORDER, PLAN_CAP, TARGETS, FacilityId, LifeSnapshot, PlanItem, facility_slot_cap

_FAC_ZH = {"metal": "金屬", "wood": "木材", "cloth": "布料", "medicine": "藥品", "food": "食材"}


def cycle_desired(have: dict[str, int]) -> dict[str, int]:
    """通用加工料固定储备；药品需求由成品储备反推。"""
    return {t: CYCLE_SIZES[t] for t in TARGETS}


def necessary_desired(have: dict[str, int]) -> dict[str, int]:
    from mm_assist.life_plan.elixir_reserve import RESERVE_GOALS, reserve_targets

    return {**cycle_desired(have), **RESERVE_GOALS, **reserve_targets(have=have)}


def _batch_out(recipe: str) -> int:
    rec = RECIPES.get(recipe) or material_recipes().get(recipe)
    return int(rec.output_n) if rec is not None else LEGACY_QUEUE_OUTPUTS.get(recipe, ('', 3))[1]


def _slot_outputs(facility,slots):
    for slot in slots:
        output=recipe_registry.queue_output(slot.recipe,sheet_id=slot.sheet_id,facility=facility)
        if output is None and slot.sheet_id:
            continue
        yield output or (slot.recipe,_batch_out(slot.recipe))


def _virtual_have(snap: LifeSnapshot) -> dict[str, int]:
    have = {k: int(v) for k, v in snap.items.items()}
    for facility,slots in snap.facilities.items():
        for name,amount in _slot_outputs(facility,slots):
            have[name] = have.get(name, 0) + amount
    return have


def _stock_totals(snap: LifeSnapshot) -> dict[str, int]:
    have = dict(snap.items)
    if snap.ok and snap.storage_items is not None and set(snap.storage_items) == {'account', 'character'}:
        for stock in snap.storage_items.values():
            for name, amount in stock.items():
                have[name] = have.get(name, 0) + amount
    return have


def needs_repair(snap: LifeSnapshot) -> bool:
    return any(float(t.durability) < DURABILITY_REPAIR_BELOW for t in snap.tools)


def _needed_batches(facility: FacilityId, projected: dict[str, int], desired: dict[str, int]) -> dict[str, int]:
    """Expand every branch; projected outputs satisfy demand but are not spendable."""
    stock = dict(projected)
    counts = dict.fromkeys(FEED_ORDER[facility], 0)
    known = material_recipes()

    def require(name: str, amount: int) -> None:
        rec = known.get(name)
        if rec is None or rec.facility != facility:
            return
        use = min(amount, max(0, stock.get(name, 0)))
        stock[name] = stock.get(name, 0) - use
        batch = batches_for(amount - use, rec.output_n)
        if name in counts:
            counts[name] += batch
        stock[name] += batch * rec.output_n - (amount - use)
        for mat, qty in rec.inputs.items():
            require(mat, batch * qty)

    for name, amount in desired.items():
        require(name, amount)
    return counts


def _pick_feed(facility: FacilityId, have: dict[str, int], desired: dict[str, int],
               *, projected: dict[str, int] | None = None) -> str:
    needed = _needed_batches(facility, projected if projected is not None else have, desired)
    for recipe in FEED_ORDER[facility]:
        if (needed[recipe] > 0 and can_afford(recipe, have)
                and recipe_registry.feed_registered(recipe)):
            return recipe
    return ""


def _slot_free(
    snap: LifeSnapshot,
    fac: FacilityId,
    extra_free: dict[str, int] | None = None,
    extra_occ: dict[str, int] | None = None,
) -> int:
    cap = facility_slot_cap(snap.facility_slot_caps, fac)
    if cap is None:
        return 0
    occupied = len(snap.facilities.get(fac) or ())
    extra = int((extra_free or {}).get(fac, 0) or 0)
    planned = int((extra_occ or {}).get(fac, 0) or 0)
    return max(0, cap - occupied + extra - planned)


def _slot_material_needs(fac: FacilityId, free: int, available: dict[str, int],
                          projected: dict[str, int], desired: dict[str, int],
                          supply_have: dict[str, int] | None = None) -> dict[str, int]:
    supply_have = available if supply_have is None else supply_have
    needed = _needed_batches(fac, projected, desired)
    for recipe in FEED_ORDER[fac]:
        if not recipe_registry.feed_registered(recipe):
            continue
        count = min(free, needed[recipe])
        if count <= 0:
            continue
        for mat, qty in RECIPES[recipe].inputs.items():
            if mat not in CHAIN_RAWS[fac]:
                count = min(count, available.get(mat, 0) // qty)
            elif mat == '裝水的瓶子':
                count = min(count, (available.get(mat, 0) + 2 * available.get('空瓶', 0)) // qty)
        if count <= 0:
            continue
        return {mat: count * qty - supply_have.get(mat, 0)
                for mat, qty in RECIPES[recipe].inputs.items()
                if mat in CHAIN_RAWS[fac] and count * qty > supply_have.get(mat, 0)}
    return {}


def _gather_process(needs: dict[str, int], yields: dict[str, float] | None = None) -> PlanItem | None:
    if not needs:
        return None
    mat = max(needs, key=lambda k: needs[k])
    node = GATHER_NODE.get(mat)
    if not node:
        return None
    skill, detail = node
    yield_n = (yields or {}).get(mat, gather_click_yield(mat))
    extra = f"（按{yield_n:g}/次）" if yield_n and isfinite(yield_n) and yield_n > 0 else ""
    return PlanItem(
        id="",
        kind="gather",
        title=f"采集 {mat}",
        skill=skill,
        detail=detail,
        recipe=mat,
        gather_mode="process_mat",
        reason=f"缺{mat}×{needs[mat]}{extra}",
    )


def training_item(snap: LifeSnapshot, counts: dict[str, int] | None = None) -> PlanItem | None:
    """Each eligible skill gets a turn; fresh lower levels break round ties."""
    counts = counts or {}
    levels = {s.name: s.level for s in snap.skills}
    eligible = [pair for pair in LIFE_TRAINING_GATHER
                if levels.get(pair[0], 0) < LIFE_TRAINING_LEVEL_CAPS[pair[0]]]
    if not eligible:
        return None
    skill, detail = min(eligible, key=lambda pair: (
        counts.get(pair[0], 0), levels.get(pair[0], 99)))
    return PlanItem('', 'gather', f'练采集 {detail}', recipe=detail, skill=skill,
                    detail=detail, gather_mode='skill',
                    reason='本批同一目标；批间均衡轮换，同轮低等级优先')


def training_target_allowed(item: PlanItem, snap: LifeSnapshot, *, automatic: bool = False) -> bool:
    level = next((s.level for s in snap.skills if s.name == item.skill), 0)
    pair = (item.skill, item.detail)
    if automatic:
        return (level < LIFE_TRAINING_LEVEL_CAPS.get(item.skill, 0)
                and pair in LIFE_TRAINING_GATHER)
    if pair in SKILL_GATHER:
        return True
    return any(item.detail == detail and level >= threshold
               for threshold, detail in TRAINING_UPGRADES.get(item.skill, ()))


def group_plan_actions(items: list[PlanItem]) -> list[PlanItem]:
    """Reduce switches in newly generated plans without crossing action barriers."""
    out: list[PlanItem] = []
    for (kind, _), adjacent in groupby(items, key=lambda item: (item.kind,
            item.facility if item.kind=='feed' else item.gather_mode if item.kind=='gather' else None)):
        run = list(adjacent)
        if kind == "repair":
            out.extend(run)
            continue
        groups: dict[tuple, list[PlanItem]] = {}
        for item in run:
            key = (item.facility, item.recipe, item.skill, item.detail, item.gather_mode)
            if item.kind == "gather":
                key = (item.recipe or item.detail, item.detail, item.skill, item.gather_mode)
            groups.setdefault(key, []).append(item)
        ordered = (item for group in groups.values() for item in group)
        out.extend(replace(item, id=slot.id) for slot, item in zip(run, ordered))
    return out


def plan_life(
    snap: LifeSnapshot,
    *,
    start_id: int = 1,
    blocked_facilities: frozenset[str] | None = None,
    training_counts: dict[str, int] | None = None,
    reserved_feeds: dict[str, int] | None = None,
    training_target: PlanItem | None = None,
    gather_yields: dict[str, float] | None = None,
) -> list[PlanItem]:
    if not snap.ok:
        return []
    items: list[PlanItem] = []
    seq = start_id
    supply_have = _stock_totals(snap)
    projected = _virtual_have(replace(snap, items=supply_have))
    for recipe, count in (reserved_feeds or {}).items():
        projected[recipe] = projected.get(recipe, 0) + count * _batch_out(recipe)
    have = dict(snap.items)
    desired = necessary_desired(projected)
    blocked = frozenset(blocked_facilities or ())
    yields = gather_yields or {}
    supply: list[tuple[PlanItem, int]] = []

    def add_supply(needs: dict[str, int]) -> None:
        item = _gather_process(needs, yields)
        if item is None or item.detail not in WIRED_GATHER_DETAILS:
            return
        yield_n = yields.get(item.recipe, gather_click_yield(item.recipe))
        count = (ceil(needs[item.recipe] / yield_n)
                 if yield_n and isfinite(yield_n) and yield_n > 0 else 1)
        supply.append((item, min(PLAN_CAP, count)))

    def push(item: PlanItem) -> None:
        nonlocal seq
        if len(items) >= PLAN_CAP:
            return
        items.append(replace(item, id=f"p{seq}"))
        seq += 1

    if needs_repair(snap):
        push(
            PlanItem(
                id="",
                kind="repair",
                title="一键修理全部工具",
                reason="工具耐久<1",
            )
        )

    for fac in FACILITY_ORDER:
        slots = snap.facilities.get(fac, ())
        n_done = sum(1 for s in slots if s.done)
        if n_done >= (1 if fac=='food' else CLAIM_DONE_MIN) and len(items) < PLAN_CAP:
            push(
                PlanItem(
                    id="",
                    kind="claim",
                    title=f"领取 {_FAC_ZH.get(fac, fac)}",
                    facility=fac,
                    recipe="",
                    reason=f"{fac} 已完成{n_done}格",
                )
            )

    extra_free: dict[str, int] = {}
    for it in items:
        if it.kind != "claim" or not it.facility:
            continue
        fac = str(it.facility)
        extra_free[fac] = sum(1 for s in (snap.facilities.get(fac) or ()) if s.done)
        for name,amount in _slot_outputs(fac,(slot for slot in snap.facilities.get(fac,()) if slot.done)):
            have[name] = have.get(name, 0) + amount
            supply_have[name] = supply_have.get(name, 0) + amount
    extra_occ: dict[str, int] = {f: 0 for f in FACILITY_ORDER}
    for recipe, count in (reserved_feeds or {}).items():
        rec = RECIPES.get(recipe) or material_recipes().get(recipe)
        fac = rec.facility if rec is not None else LEGACY_QUEUE_OUTPUTS[recipe][0]
        extra_occ[fac] += count

    def free_slots(fac: FacilityId) -> int:
        return _slot_free(snap, fac, extra_free, extra_occ)

    for fac in FACILITY_ORDER:
        if fac in blocked:
            continue
        free = free_slots(fac)
        while free > 0 and len(items) < PLAN_CAP:
            recipe = _pick_feed(fac, have, desired, projected=projected)
            if not recipe:
                break
            push(
                PlanItem(
                    id="",
                    kind="feed",
                    title=f"投料 {recipe}",
                    facility=fac,
                    recipe=recipe,
                    reason=f"{fac} 空位{free}",
                )
            )
            for mat, qty in RECIPES[recipe].inputs.items():
                have[mat] = have.get(mat, 0) - qty
                supply_have[mat] = supply_have.get(mat, 0) - qty
                projected[mat] = projected.get(mat, 0) - qty
            projected[recipe] = projected.get(recipe, 0) + _batch_out(recipe)
            extra_occ[fac] = extra_occ.get(fac, 0) + 1
            free -= 1

    for fac in FACILITY_ORDER:
        if fac in blocked or len(items) >= PLAN_CAP:
            continue
        raw_needs = _slot_material_needs(fac, free_slots(fac), have, projected, desired, supply_have)
        add_supply(raw_needs)

    from mm_assist.life_plan.acquisition import acquisition_plan
    reserve_routes = acquisition_plan(projected, desired)
    scheduled = {p.recipe for p, _ in supply}
    reserve_needs = {row['name']: row['missing'] for row in reserve_routes['gather']
                  if row['ready'] and row['name'] not in scheduled
                  and GATHER_NODE[row['name']][1] in WIRED_GATHER_DETAILS}
    if not supply:
        add_supply(reserve_needs)

    if supply:
        for turn in range(max(count for _, count in supply)):
            for item, count in supply:
                if turn < count:
                    push(item)
        while len(items) < PLAN_CAP:
            for item, _ in supply:
                push(item)
        return group_plan_actions(items[:PLAN_CAP])

    training = (training_target if training_target is not None
                and training_target_allowed(training_target, snap, automatic=True)
                else training_item(snap, training_counts))
    while training is not None and len(items) < PLAN_CAP:
        push(training)
    return group_plan_actions(items[:PLAN_CAP])


def insert_repair_next(queue: list[PlanItem], *, after_id: str, seq: int) -> tuple[list[PlanItem], int]:
    """当前这条做完后插入一键修理。队里已有修理则不动。"""
    if any(x.kind == "repair" for x in queue):
        return list(queue), seq
    repair = PlanItem(
        id=f"p{int(seq)}",
        kind="repair",
        title="一键修理全部工具",
        reason="工具耐久<1",
    )
    nxt = int(seq) + 1
    out: list[PlanItem] = []
    placed = False
    for item in queue:
        out.append(item)
        if item.id == after_id:
            out.append(repair)
            placed = True
    if not placed:
        out = [repair, *queue]
    return out[:PLAN_CAP], nxt


def apply_done(queue: list[PlanItem], item_id: str) -> list[PlanItem]:
    return [x for x in queue if x.id != item_id]
