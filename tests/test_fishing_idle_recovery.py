from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import controller
from test_fishing_runtime import session, fact


@pytest.mark.parametrize('phase', [0, 3, 4, 5])
def test_confirmed_idle_after_unacknowledged_cast_seeks_then_uses_new_rod(session, phase):
    session.tick(fact())
    session.clock[0] += 9
    state = session.tick(fact(phase=phase, button=4))
    assert state.running and not state.fishing.pending
    assert session.walks == [True] and session.actions == ['cast'] and not session.navigations
    assert not state.fishing.completed
    session.tick(fact(phase=phase, button=4))
    assert session.walks == [True, True]
    session.reader.seek_result = fact()
    state = session.tick(fact(phase=phase, button=4))
    assert session.actions == ['cast', 'cast'] and not session.navigations
    assert state.fishing.pending == 'cast'


@pytest.mark.parametrize('fault', ['busy', 'missing_stp', 'old_stp', 'covered', 'rod', 'stop', 'hook', 'owner'])
def test_idle_recovery_requires_new_idle_and_excludes_current_fishing_controls(session, monkeypatch, fault):
    session.tick(fact())
    pending_at = controller.get_controller().fishing.pending_at
    session.clock[0] += 9
    row = fact(phase=3, button=4)
    sample = NS(fresh=True, stp=0, timestamp=session.clock[0])
    if fault == 'busy':sample.stp = 1
    elif fault == 'missing_stp':sample.fresh = False
    elif fault == 'old_stp':sample.timestamp = pending_at
    elif fault == 'covered':row['hud_idle_page'] = False
    elif fault in {'rod','stop','hook'}:
        row = fact(phase=3, button={'rod':6,'stop':1,'hook':7}[fault])
    elif fault == 'owner':row['identity'][5] += 1
    monkeypatch.setattr('mm_assist.life_plan.action_finish.read_completion_stp', lambda: sample)
    state = session.tick(row)
    assert not session.walks and session.actions == ['cast']


def test_cast_still_within_confirmation_window_is_not_recovered_or_repeated(session):
    session.tick(fact())
    session.clock[0] += 6
    state = session.tick(fact(phase=3, button=4))
    assert state.running and state.fishing.pending == 'cast'
    assert not session.walks and session.actions == ['cast']


def test_active_game_wait_or_bite_never_uses_idle_cast_recovery(session):
    session.tick(fact())
    session.clock[0] += 9
    state = session.tick(fact(phase=1, button=1))
    assert state.running and state.fishing.active_round and not state.fishing.pending
    assert not session.walks


def test_crossing_timeout_during_inventory_read_uses_current_time_for_idle_recovery(session, monkeypatch):
    session.tick(fact())
    pending_at = controller.get_controller().fishing.pending_at
    session.clock[0] = pending_at + 7.85
    original = session.reader.read_fishing_state
    def read(*a, **k):
        if k.get('inventory'):session.clock[0] += .2
        return original(*a, **k)
    monkeypatch.setattr(session.reader, 'read_fishing_state', read)
    state = session.tick(fact(phase=0, button=4))
    assert state.running and not state.fishing.pending
    assert session.walks == [True] and session.actions == ['cast']
