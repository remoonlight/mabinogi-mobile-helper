from dataclasses import replace

import pytest

from mm_assist.life_plan.fishing import FishingLoop
from test_observer_life_tasks import fish
from test_fishing_runtime import fact, session


@pytest.mark.parametrize('phase', ['wait', 'bite'])
def test_delayed_fresh_cast_ack_precedes_timeout(phase):
    loop = FishingLoop()
    assert loop.decide(fish(), now=1).action == 'cast'
    current = fish(10, phase=phase, cast_prompt='')
    assert loop.decide(current, now=10).action == 'wait'
    assert loop.active_round and not loop.pending and not loop.stopped
    assert len(loop.used_prompts) == 1


@pytest.mark.parametrize('ack', ['cooldown', 'phase', 'cast'])
def test_delayed_fresh_pull_ack_precedes_timeout_without_repeating_pull(ack):
    loop = FishingLoop(immediate_hook=True)
    loop.decide(fish(), now=1)
    loop.decide(fish(2, phase='wait', cast_prompt=''), now=2)
    assert loop.decide(fish(3, phase='bite', cast_prompt='', pull_prompt='hook'), now=3).action == 'pull'
    current = fish(12, phase='wait' if ack == 'phase' else 'bite', cooldown=1 if ack == 'cooldown' else 0,
        cast_prompt='next' if ack == 'cast' else '', pull_prompt='' if ack == 'cast' else 'hook')
    decision = loop.decide(current, now=12)
    assert decision.action != 'stop' and decision.action != 'pull' and not loop.stopped
    assert loop.pull_confirmed or loop.awaiting_loot


@pytest.mark.parametrize('fault', ['stale', 'invalid', 'same_sequence', 'owner'])
def test_unusable_frame_cannot_be_treated_as_ack_or_timeout_evidence(fault):
    loop = FishingLoop()
    loop.decide(fish(), now=1)
    current = fish(10, phase='wait', cast_prompt='')
    current = replace(current, **{
        'stale': {'sampled_at': 1}, 'invalid': {'gauge': float('nan')},
        'same_sequence': {'sequence': 1}, 'owner': {'owner': ('other',)},
    }[fault])
    decision = loop.decide(current, now=10)
    assert decision.action == ('stop' if fault == 'owner' else 'wait')
    assert loop.pending == 'cast' and not loop.active_round


def test_fresh_unchanged_cast_still_stops_without_duplicate_input():
    loop = FishingLoop()
    loop.decide(fish(), now=1)
    decision = loop.decide(fish(10), now=10)
    assert decision.action == 'stop' and '未获确认' in decision.message
    assert loop.pending == 'cast' and len(loop.used_prompts) == 1


def test_runtime_missing_gauge_reads_then_delayed_ack_continue_original_cast(session, monkeypatch):
    session.tick(fact())
    original = session.reader.read_fishing_state
    unavailable = [True]
    def read(*a, **k):
        if unavailable[0]:
            k['diagnostics']['error'] = 'fishing gauge bounds'
            return None
        return original(*a, **k)
    monkeypatch.setattr(session.reader, 'read_fishing_state', read)
    session.clock[0] += 7.5
    state = session.tick()
    assert state.running and state.fishing.pending == 'cast'
    unavailable[0] = False
    session.clock[0] += 1
    state = session.tick(fact(phase=1, button=1))
    assert state.running and state.fishing.active_round and not state.fishing.pending
    assert session.actions == ['cast']
    session.tick(fact(phase=2, button=7))
    assert session.actions == ['cast', 'pull']
