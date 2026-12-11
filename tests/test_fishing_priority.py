from copy import deepcopy

import pytest

from mm_assist.life_plan import fishing_runtime as runtime
from test_fishing_runtime import fact, session


@pytest.mark.parametrize('hit',['missing','disabled'])
def test_native_cast_without_usable_geometry_waits_without_movement(session,hit):
    session.prepare_rod()
    row=fact()
    if hit=='missing':row['buttons']={}
    else:row['buttons']['cast']['usable']=False
    for _ in range(30):state=session.tick(row)
    assert state.running and not session.walks and not session.actions
    assert '已识别钓鱼' in state.current_action
    session.tick(fact())
    assert session.actions==['cast'] and not session.walks


def test_current_cast_conflict_waits_then_new_confirmed_idle_seeks_immediately(session,monkeypatch):
    session.prepare_rod()
    original=session.reader.read_fishing_state
    def changed(*a,inventory=False,**k):
        value=original(*a,inventory=inventory,**k)
        if inventory:
            value['data']['button_state_raw']=4;value['buttons']={}
        return value
    monkeypatch.setattr(session.reader,'read_fishing_state',changed)
    session.tick(fact())
    assert not session.walks and not session.actions
    monkeypatch.setattr(session.reader,'read_fishing_state',original)
    session.tick(fact(button=4))
    assert session.walks == [True] and not session.actions
    session.tick(fact())
    assert session.actions==['cast'] and session.walks == [True]


def test_drag_stops_on_native_cast_even_before_geometry_is_ready(session,monkeypatch):
    row=fact();row['buttons']={};row['sampled_ts']=session.clock[0]
    session.reader.current=deepcopy(row)
    callbacks=[]
    def drag(*a,until,**k):
        callbacks.append(until())
        assert callbacks==[True]
        return True
    monkeypatch.setattr('mm_assist.safety.input.drag_client',drag)
    result=session.seek_native(session.reader,session.win,runtime._owner(row),cancelled=lambda:False)
    assert result['data']['button_state_raw']==6 and not result['buttons']


@pytest.mark.parametrize('phase',[1,2])
def test_native_cast_takes_priority_over_stale_active_phase(session,phase):
    state=session.tick(fact(phase=phase,button=6))
    assert session.actions==['cast'] and not session.walks
    assert state.fishing.pending=='cast' and not state.fishing.active_round
