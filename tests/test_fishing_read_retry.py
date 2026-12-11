from copy import deepcopy

import pytest

from mm_assist.life_plan import fishing_runtime as runtime
from test_fishing_runtime import fact, session

NATIVE_DISPATCH=runtime._dispatch


@pytest.mark.parametrize('action',['cast','pull'])
@pytest.mark.parametrize('read_number',[1,2])
def test_missing_read_before_click_or_down_waits_then_revalidates_without_duplicate(session,monkeypatch,action,read_number):
    if action=='pull':session.tick(fact(phase=1,button=1))
    row=fact(phase=2 if action=='pull' else 1 if action=='mode' else 5,
             button=7 if action=='pull' else 1 if action=='mode' else 6,auto=action in {'mode','confirm'})
    reading=[False];calls=[0];failed=[False];downs=[]
    original=session.reader.read_fishing_state
    def read(*a,**k):
        if reading[0]:
            calls[0]+=1
            if not failed[0] and calls[0]==read_number:
                failed[0]=True
                k['diagnostics']['error']='heap_read_busy'
                return None
        return original(*a,**k)
    def dispatch(*a,**k):
        reading[0]=True;calls[0]=0
        try:return NATIVE_DISPATCH(*a,**k)
        finally:reading[0]=False
    def click(*a,**k):
        assert k['before_down']()
        downs.append(action)
        return True
    monkeypatch.setattr(session.reader,'read_fishing_state',read)
    monkeypatch.setattr(runtime,'_dispatch',dispatch)
    monkeypatch.setattr('mm_assist.safety.input.click_client',click)
    state=session.tick(row)
    assert state.running and not state.fishing.stopped and not downs
    assert not state.fishing.pending and not state.fishing.used_prompts
    assert 'heap_read_busy' in state.current_action
    session.clock[0]+=.2
    state=session.tick(row)
    assert state.running and downs==[action]
    session.tick(row)
    assert downs==[action]


def test_missing_read_after_sent_cast_preserves_pending_and_token(session):
    state=session.tick(fact())
    prompts=deepcopy(state.fishing.used_prompts)
    session.reader.current=None
    state=session.tick()
    assert state.running and state.fishing.pending=='cast'
    assert state.fishing.used_prompts==prompts and session.actions==['cast']


def test_stale_fact_is_retryable_but_changed_owner_remains_fatal():
    with pytest.raises(runtime.FishingReadNotReady):runtime.frame_from_fact(fact(),now=101)
    invalid=fact();invalid['identity'][5]=0
    with pytest.raises(ValueError) as error:runtime.frame_from_fact(invalid,now=100)
    assert not isinstance(error.value,runtime.FishingReadNotReady)
