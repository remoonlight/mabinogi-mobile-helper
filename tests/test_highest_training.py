import pytest

from mm_assist.life_plan import controller, planner
from mm_assist.life_plan.recipes import LIFE_TRAINING_LEVEL_CAPS, SKILL_GATHER
from mm_assist.life_plan.types import LifeSnapshot, PlanItem, SkillGrowth


TARGETS = {
    '收割': '稻米', '鋤地': '南瓜', '日常採集': '蜘蛛絲團', '伐木': '雷擊樹',
    '採礦': '隕鐵礦脈', '採集藥草': '柔柔蘑菇', '剪羊毛': '雲絮羊', '昆蟲採集': '荒涼的昆蟲群',
}


def snapshot(skill, level):
    skills = tuple(SkillGrowth(name, cap if name != skill else level, 0)
                   for name, cap in LIFE_TRAINING_LEVEL_CAPS.items()
                   if name != skill or level is not None)
    return LifeSnapshot(ok=True, items=planner.necessary_desired({}), skills=skills, taken_at=1000)


@pytest.mark.parametrize('skill,level', [
    ('收割', None), ('鋤地', 1), ('日常採集', 19), ('伐木', 29),
    ('採礦', None), ('採集藥草', 1), ('剪羊毛', 19), ('昆蟲採集', 29),
    ('收割', 1), ('收割', 19), ('收割', 29),
])
def test_life_training_always_selects_highest_target(skill, level):
    target = TARGETS[skill]
    snap = snapshot(skill, level)
    old = dict(SKILL_GATHER)[skill]
    held = PlanItem('old', 'gather', old, skill=skill, recipe=old, detail=old, gather_mode='skill')
    planned = planner.plan_life(snap, training_target=held)
    assert len(planned) == 10
    assert {(p.skill, p.detail, p.recipe) for p in planned} == {(skill, target, target)}
    assert not planner.training_target_allowed(held, snap, automatic=True)
    assert planner.training_target_allowed(planned[0], snap, automatic=True)


@pytest.mark.parametrize('skill,target', TARGETS.items())
def test_highest_training_keeps_manual_level_gate_and_automatic_cap(skill, target):
    item = PlanItem('test', 'gather', target, skill=skill, recipe=target, detail=target, gather_mode='skill')
    assert not planner.training_target_allowed(item, snapshot(skill, 1))
    capped = snapshot(skill, LIFE_TRAINING_LEVEL_CAPS[skill])
    assert not planner.training_target_allowed(item, capped, automatic=True)
    assert planner.plan_life(capped) == []


def test_highest_training_survives_pause_resume_without_changing_batch():
    controller.reset_controller_for_tests()
    try:
        state = controller.start_life(snapshot=snapshot('採礦', 1), now=1000)
        assert len(state.queue) == 10 and all(p.detail == '隕鐵礦脈' for p in state.queue)
        ids = [p.id for p in state.queue]
        controller.pause_life()
        state = controller.resume_life(now=1001)
        assert [p.id for p in state.queue] == ids
        assert all(p.detail == '隕鐵礦脈' for p in state.queue)
    finally:
        controller.reset_controller_for_tests()
