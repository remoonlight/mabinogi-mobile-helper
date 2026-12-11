import pytest

from mm_assist.life_plan import controller
from mm_assist.life_plan.fishing import FishingLoop
from mm_assist.life_plan.types import LifeSnapshot
from mm_assist.life_plan.tasks import LifeTask
from test_fishing_runtime import session, fact
from test_observer_life_tasks import fish


@pytest.mark.parametrize('unready', ['missing', 'disabled', 'cooldown'])
def test_first_hook_waits_for_usable_button_then_pulls_once_without_rebound(session, unready):
    session.tick(fact())
    session.tick(fact(phase=1, button=1))
    row = fact(phase=2, button=7)
    if unready == 'missing':row['buttons'] = {}
    elif unready == 'disabled':row['buttons']['pull']['usable'] = False
    else:row['data']['cooldown'] = .1
    for _ in range(3):
        state = session.tick(row)
        assert session.actions == ['cast'] and state.running
    row = fact(phase=2, button=7)
    row['data']['gauge'] = 60
    state = session.tick(row)
    assert session.actions == ['cast', 'pull'] and state.fishing.pending == 'pull'
    assert state.current_action == '上钩立即响应一次'
    session.tick(row)
    assert session.actions == ['cast', 'pull']


def test_adopted_bite_before_button_is_usable_still_pulls_once(session):
    row = fact(phase=2, button=7)
    row['buttons'] = {}
    state = session.tick(row)
    assert state.fishing.active_round and not session.actions
    session.tick(fact(phase=2, button=7))
    session.tick(fact(phase=2, button=7))
    assert session.actions == ['pull']


def test_later_pull_keeps_rebound_and_new_prompt_requirement():
    loop = FishingLoop(immediate_hook=True)
    loop.decide(fish(), now=1)
    loop.decide(fish(2, phase='wait', cast_prompt=''), now=2)
    assert loop.decide(fish(3, phase='bite', cast_prompt='', pull_prompt='a', gauge=80), now=3).action == 'pull'
    assert loop.decide(fish(4, phase='bite', cast_prompt='', pull_prompt='a', cooldown=1, gauge=80), now=4).action == 'wait'
    assert loop.decide(fish(5, phase='bite', cast_prompt='', pull_prompt='b', gauge=60), now=5).action == 'wait'
    assert loop.decide(fish(6, phase='bite', cast_prompt='', pull_prompt='a', gauge=70), now=6).action == 'wait'
    assert loop.decide(fish(7, phase='bite', cast_prompt='', pull_prompt='b', gauge=80), now=7).action == 'pull'


def test_new_round_gets_its_own_first_usable_hook(session):
    controller.reset_controller_for_tests()
    controller.start_life(task=LifeTask('fishing'), snapshot=LifeSnapshot(True), now=1)
    for count in (1, 2):
        session.tick(fact(inventory={'鱼': count}))
        session.tick(fact(phase=1, button=1, inventory={'鱼': count}))
        row = fact(phase=2, button=7, inventory={'鱼': count})
        row['buttons'] = {}
        session.tick(row)
        session.tick(fact(phase=2, button=7, inventory={'鱼': count}))
        session.tick(fact(phase=3, button=4, inventory={'鱼': count+1}))
    assert session.actions == ['cast', 'pull', 'cast', 'pull']
