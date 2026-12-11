from dataclasses import replace

import pytest

from mm_assist.life_plan.controller import (
    acknowledge_done, get_controller, pause_life, reset_controller_for_tests, start_life,
)
from mm_assist.life_plan.fishing import FishingFrame, FishingLoop
from mm_assist.life_plan.quest_tasks import QuestFrame, QuestLoop, QuestTask
from mm_assist.life_plan.tasks import LifeTask, plan_task
from mm_assist.life_plan.types import FACILITY_ORDER, LifeSnapshot, QueueSlot, ToolDurability
from mm_assist.life_plan.task_verify import verify_task_result


def snapshot(**kwargs):
    return LifeSnapshot(True, facilities={name: () for name in FACILITY_ORDER},
                        facility_slot_caps={name: 5 for name in FACILITY_ORDER}, **kwargs)


def test_workbench_limits_selected_recipes_and_reserves_shared_inputs():
    task = LifeTask('workbench', recipes=('木材', '木材+'))
    plans = plan_task(task, snapshot(items={'原木': 20, '木材': 3, '樹液': 4, '羊毛': 100}))
    assert [item.recipe for item in plans] == ['木材', '木材+', '木材']
    assert all(item.facility == 'wood' for item in plans)
    assert all(item.kind == 'feed' for item in plans)


def test_claim_only_does_not_feed_gather_or_train_and_claims_one_done_slot():
    snap = replace(snapshot(items={'原木': 100}), facilities={'wood': (QueueSlot('木材', True),)})
    plans = plan_task(LifeTask('workbench', recipes=('木材',), auto_feed=False), snap)
    assert [(item.kind, item.facility) for item in plans] == [('claim', 'wood')]
    assert plan_task(LifeTask('workbench', recipes=('木材',), auto_claim=False),
                     replace(snap, facility_slot_caps={'wood': 1})) == []


def test_task_planning_waits_for_unknown_capacity_and_only_gathers_when_selected():
    task = LifeTask('workbench', recipes=('木材',))
    assert plan_task(task, snapshot()) == []
    assert plan_task(replace(task, auto_gather=True), replace(snapshot(), facility_slot_caps={})) == []
    plans = plan_task(replace(task, auto_gather=True), snapshot())
    assert [(item.kind, item.recipe, item.gather_mode) for item in plans] == [('gather', '原木', 'task')]


def test_finite_gather_stops_without_training_or_replanning():
    reset_controller_for_tests()
    try:
        state = start_life(snapshot=snapshot(), now=100,
                           task=LifeTask('gather', material='樹液', rounds=3))
        assert len(state.queue) == 3
        for expected in range(1, 4):
            state = acknowledge_done(state.current.id, run_started_at=100, now=100+expected)
            assert state.task_completed == expected
        assert not state.running and not state.queue
        assert state.current_action == '专项任务已完成'
    finally:
        reset_controller_for_tests()


def test_manual_batch_refill_preserves_remaining_rounds_and_pause():
    reset_controller_for_tests()
    try:
        state = start_life(snapshot=snapshot(), now=100,
                           task=LifeTask('gather', material='樹液', rounds=12))
        ids = [item.id for item in state.queue]
        for item_id in ids:
            state = acknowledge_done(item_id, run_started_at=100, now=101, snapshot=snapshot())
        assert state.task_completed == 10
        assert len(state.queue) == 2
        assert all(item.gather_mode == 'task' and item.recipe == '樹液' for item in state.queue)
        paused = pause_life()
        assert paused.task == state.task and paused.paused
        assert get_controller().task_completed == 10
    finally:
        reset_controller_for_tests()


def test_task_repair_precedes_gather_and_one_shot_repair_ends():
    snap = snapshot(tools=(ToolDurability('工具', .1, 100),))
    plans = plan_task(LifeTask('gather', material='樹液', rounds=1), snap)
    assert [item.kind for item in plans] == ['repair', 'gather']
    reset_controller_for_tests()
    try:
        state = start_life(snapshot=snap, now=100, task=LifeTask('repair'))
        state = acknowledge_done(state.current.id, run_started_at=100)
        assert state.task_completed == 1 and not state.running
        assert not state.queue
    finally:
        reset_controller_for_tests()
    full = snapshot(tools=(ToolDurability('工具', 100, 100),))
    assert plan_task(LifeTask('repair'), full) == []
    reset_controller_for_tests()
    try:
        state = start_life(snapshot=full, now=100, task=LifeTask('repair'))
        assert not state.running and not state.queue and state.task_completed == 0
        assert state.current_action == '工具已满耐久，无需修理'
    finally:
        reset_controller_for_tests()


def test_task_options_refuse_invalid_or_retired_requests():
    for build in (lambda: LifeTask('workbench', recipes=('木材',), auto_feed=False, auto_claim=False),
                  lambda: LifeTask('gather', material='樹液', rounds=True),
                  lambda: LifeTask('workbench', recipes=('木材', '木材')),
                  lambda: LifeTask('gather', material='魔力起爆劑')):
        with pytest.raises(ValueError):
            build()


def fish(sequence=1, **kwargs):
    return replace(FishingFrame(('pid', 'birth', 'character', 'scene'), sequence, float(sequence),
        'idle', True, False, 20, 0, 100, 0, 'cast-1', inventory=(('鱼', 0),)), **kwargs)


def test_fishing_casts_once_waits_for_ack_and_never_spams():
    loop = FishingLoop()
    assert loop.decide(fish(), now=1).action == 'cast'
    assert loop.decide(fish(2), now=2).action == 'wait'
    assert loop.decide(fish(11), now=11).action == 'stop'
    assert loop.pending == 'cast'
    assert len(loop.used_prompts) == 1


def test_fishing_pulls_once_on_rebound_and_requires_received_loot():
    loop = FishingLoop(rounds=1)
    assert loop.decide(fish(), now=1).action == 'cast'
    assert loop.decide(fish(2, phase='wait'), now=2).action == 'wait'
    assert loop.decide(fish(3, phase='bite', gauge=80, pull_prompt='bite-1'), now=3).action == 'wait'
    assert loop.decide(fish(4, phase='bite', gauge=60, pull_prompt='bite-1'), now=4).action == 'wait'
    assert loop.decide(fish(5, phase='bite', gauge=70, pull_prompt='bite-1'), now=5).action == 'pull'
    assert loop.decide(fish(6, phase='bite', gauge=80, pull_prompt='bite-1'), now=6).action == 'wait'
    assert loop.decide(fish(7, phase='success'), now=7).action == 'wait'
    assert loop.completed == 0
    assert loop.decide(fish(8, phase='success', inventory=(('鱼', 2),), reward_names=('鱼',)), now=8).action == 'stop'
    assert loop.completed == 1 and loop.caught == {'鱼': 2}


def test_fishing_unknown_paused_other_owner_and_builtin_auto_do_not_emit_input():
    loop = FishingLoop()
    assert loop.decide(fish(), now=1, paused=True).action == 'wait'
    assert loop.decide(fish(), now=3).action == 'wait'
    assert not loop.used_prompts
    assert loop.decide(fish(4, builtin_auto=True), now=4).action == 'stop'
    other = FishingLoop()
    assert other.decide(fish(), now=1).action == 'cast'
    assert other.decide(fish(2, owner=('other',)), now=2).action == 'stop'


def quest(sequence=1, **kwargs):
    return replace(QuestFrame(('pid', 'birth', 'character', 'run'), sequence, float(sequence),
        'noticeboard', 10, 20, 'shop-1', 'shop', controls=('buy_scroll',),
        gold=100, quoted_cost=30, item_id=40), **kwargs)


def test_noticeboard_purchase_requires_both_deduction_and_receipt_then_uses_scroll():
    loop = QuestLoop(QuestTask('noticeboard', (10,), gold_budget=30))
    assert loop.decide(quest(), now=1).action == 'buy_scroll'
    assert loop.decide(quest(2, gold=70, receipt='receipt-1'), now=2).action == 'wait'
    assert loop.spent == 0
    action = loop.decide(quest(3, gold=70, item_count=1, receipt='receipt-1',
        stage='scroll', scope='scroll-1', controls=('use_scroll',)), now=3)
    assert loop.spent == 30 and action.action == 'use_scroll'
    assert loop.decide(quest(4, gold=70, item_count=1), now=4).action == 'wait'
    assert len(loop.used_tokens) == 2


def test_quest_claim_is_not_completed_until_independent_reward_receipt():
    loop = QuestLoop(QuestTask('parttime', (10,)))
    first = quest(mode='parttime', stage='reward', quest_complete=True, controls=('claim',))
    assert loop.decide(first, now=1).action == 'claim'
    assert loop.decide(replace(first, sequence=2, sampled_at=2), now=2).action == 'wait'
    assert not loop.completed
    end = replace(first, sequence=3, sampled_at=3, reward_received=True, receipt='reward-1')
    assert loop.decide(end, now=3).action == 'stop'
    assert loop.completed == {10}


def test_quest_budget_scope_changes_and_unconfirmed_actions_never_repeat_purchase():
    assert QuestLoop(QuestTask('noticeboard', (10,), 29)).decide(quest(), now=1).action == 'stop'
    loop = QuestLoop(QuestTask('noticeboard', (10,), 60))
    assert loop.decide(quest(), now=1).action == 'buy_scroll'
    assert loop.decide(quest(2, scope='shop-recreated'), now=2).action == 'wait'
    assert loop.decide(quest(70), now=70).action == 'stop'
    assert len(loop.used_tokens) == 1
    other = QuestLoop(QuestTask('noticeboard', (10,), 60))
    assert other.decide(quest(quest_id=11), now=1).action == 'stop'


def witnessed(**kwargs):
    return snapshot(evidence={'process': {'pid': 1, 'birth': 'offline'},
        'roots': [{'component': 'items', 'instance': 100, 'links': [(101, 200)]}]}, **kwargs)


def test_task_business_verification_refuses_fake_feed_without_cost_or_new_queue_identity():
    from mm_assist.life_plan.types import PlanItem

    item = PlanItem('p1', 'feed', '投料 木材', facility='wood', recipe='木材')
    before = witnessed(items={'原木': 20}, taken_at=1)
    slot = QueueSlot('木材', False, sheet_id=8, start_ms=100, end_ms=200)
    after = replace(before, items={'原木': 10}, facilities={'wood': (slot,)}, taken_at=2)
    assert verify_task_result(item, before, after)
    assert not verify_task_result(item, before, replace(after, items={'原木': 20}))
    assert not verify_task_result(item, before, replace(after, facilities={'wood': ()}))
    assert not verify_task_result(item, before, replace(after, facilities={'wood': (replace(slot, start_ms=0),)}))
    assert not verify_task_result(item, before, replace(after, evidence={}))


def test_task_claim_requires_received_products_and_fewer_completed_slots():
    from mm_assist.life_plan.types import PlanItem

    item = PlanItem('p1', 'claim', '领取 木材', facility='wood')
    before = replace(witnessed(items={'木材': 0}, taken_at=1),
                     facilities={'wood': (QueueSlot('木材', True),)})
    after = replace(before, items={'木材': 3}, facilities={'wood': ()}, taken_at=2)
    assert verify_task_result(item, before, after)
    assert not verify_task_result(item, before, replace(after, items={'木材': 0}))
    assert not verify_task_result(item, before, replace(after, facilities=before.facilities))


def test_task_net_gain_and_repair_are_bound_to_same_inventory_owner():
    from mm_assist.life_plan.types import PlanItem

    before = witnessed(items={'樹液': 2}, tools=(ToolDurability('斧头', 1, 10),), taken_at=1)
    after = replace(before, items={'樹液': 3}, tools=(ToolDurability('斧头', 10, 10),), taken_at=2)
    gather = PlanItem('p1', 'gather', '采集 樹液', recipe='樹液')
    repair = PlanItem('p2', 'repair', '修理工具')
    assert verify_task_result(gather, before, after)
    assert verify_task_result(repair, before, after)
    assert not verify_task_result(repair, before, replace(after, tools=before.tools))
    changed = {'process': before.evidence['process'],
               'roots': [{'component': 'items', 'instance': 100, 'links': [(101, 300)]}]}
    assert not verify_task_result(gather, before, replace(after, evidence=changed))


def test_quest_fill_advances_to_deliver_without_filling_twice():
    loop = QuestLoop(QuestTask('parttime', (10,)))
    first = quest(mode='parttime', stage='deliver', controls=('fill', 'deliver'), total=1)
    assert loop.decide(first, now=1).action == 'fill'
    second = replace(first, sequence=2, sampled_at=2, filled_count=1)
    assert loop.decide(second, now=2).action == 'deliver'
    assert loop.decide(replace(second, sequence=3, sampled_at=3, item_count=10), now=3).action == 'wait'
    assert not loop.completed


def test_readonly_task_reader_rejects_unowned_components_and_changed_snapshot(monkeypatch):
    from mm_assist.memory.readers import life_tasks

    values = {
        (1, '<FishingProgressStateType>k__BackingField'): 2,
        (1, '<TargetFisheryId>k__BackingField'): 3,
        (1, '<SelectedBait>k__BackingField'): 4,
        (1, '<AppliedBait>k__BackingField'): 4,
        (1, '<CurrentGauge>k__BackingField'): 70.0,
        (1, '<MaxGauge>k__BackingField'): 100.0,
        (1, '<PullingCooldownRemaining>k__BackingField'): 0.0,
        (1, '<IsAutoModeEnabled>k__BackingField'): False,
        (1, 'pullRodChanceEventEnableAt'): 1.0,
        (2, '<IsFishingAvailable>k__BackingField'): True,
        (3, '<MainButtonState>k__BackingField'): 8,
        (4, '<IsChangingChannel>k__BackingField'): False,
        (4, '<ChannelSheetId>k__BackingField'): 99,
    }
    class Objects:
        def __init__(self, snapshot):
            pass
        def field(self, pointer, key):
            return pointer, key
        def integer(self, address):
            return values[address]
        floating = flag = integer

    from types import SimpleNamespace
    validation = [True]
    monkeypatch.setattr(life_tasks, 'MemorySnapshot', lambda *a, **k:
                        SimpleNamespace(validate=lambda diagnostic: validation[0]))
    monkeypatch.setattr(life_tasks, '_Objects', Objects)
    names = ('FishingMiniGameComponent', 'FisheryComponent', 'MainButtonStateComponent',
             'ChannelIdentifierComponent', 'FrameworkSingleton')
    objects = {name: [index+1] for index, name in enumerate(names)}
    monkeypatch.setattr(life_tasks, 'current_entity_components', lambda *a: (objects, {}))
    fact = life_tasks.read_task_state(10, 20, 30, framework_rva=40, _profile='fishing')
    assert fact['data']['gauge'] == 70
    assert fact['controls_verified'] is False
    validation[0] = False
    assert life_tasks.read_task_state(10, 20, 30, framework_rva=40, _profile='fishing') is None
    validation[0] = True
    objects['FishingMiniGameComponent'] = [1, 6]
    diagnostic = {}
    assert life_tasks.read_task_state(10, 20, 30, framework_rva=40,
                                      _profile='fishing', diagnostics=diagnostic) is None
    assert 'ownership' in diagnostic['error']


def test_task_state_entry_accepts_only_the_three_readonly_profiles(monkeypatch):
    from mm_assist.memory.readers.ui_stack import Il2CppUiStackReader

    reader = object.__new__(Il2CppUiStackReader)
    calls = []
    monkeypatch.setattr(reader, '_read_mmml_window', lambda kind, **kwargs: calls.append((kind, kwargs)))
    reader.read_task_state('fishing')
    assert calls == [('task_state', {'profile': 'fishing', 'diagnostics': None})]
    with pytest.raises(ValueError):
        reader.read_task_state('load_bridge')
    assert len(calls) == 1


def test_readonly_quest_decoder_preserves_64bit_static_id_and_current_owner(monkeypatch):
    import struct
    from mm_assist.memory.readers import life_tasks, repair_intro

    static_id = 2**40+7
    class Objects:
        def field(self, obj, key):
            return obj, key
        def link(self, obj, key, kind=None):
            return {(10, '<ActiveQuests>k__BackingField'): 20,
                    (60, '<QuestStaticData>k__BackingField'): 61,
                    (60, '<Objectives>k__BackingField'): 70,
                    (70, '_items'): 71}[obj, key]
        def ptr(self, address):
            return {(20, 'keys'): 400, (20, 'values'): 500, 532: 60}[address]
        def name(self, obj):
            return {20: 'MMDictionary`2', 500: 'ActiveQuest[]'}[obj]
        def integer(self, address):
            return {(20, 'count'): 1, (20, 'version'): 1, 424: 1, 524: 1,
                    (70, '_size'): 0, (70, '_version'): 1, 95: 0,
                    (61, '<Sender>k__BackingField'): 7,
                    (60, '<StepIndex>k__BackingField'): 1}[address]
        def flag(self, address):
            assert address == (60, '<IsRewarded>k__BackingField')
            return False
        def typed(self, obj, kind):
            assert obj == 60 and kind == 'ActiveQuest'
            return obj
        def raw(self, address, size):
            assert size == 8
            return struct.pack('<q', {432: 123, (60, '<InstanceId>k__BackingField'): 123,
                (61, '<Id>k__BackingField'): static_id, (60, 'characterId'): 999}[address])

    monkeypatch.setattr(repair_intro, '_inherited_field', lambda o, obj, key: (obj, key))
    result = life_tasks._quests(Objects(), {'QuestComponent': [10]})
    assert result['quests'][0]['static_id'] == static_id
    assert result['quests'][0]['instance_id'] == 123
    assert result['quests'][0]['character_id'] == 999
