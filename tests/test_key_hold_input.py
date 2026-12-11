import ctypes
from types import SimpleNamespace as NS

import pytest

from mm_assist.safety import input as inputs


@pytest.fixture
def held(monkeypatch):
    state=NS(events=[],clock=0.,focus=True,cancel=False,lease=True,resized=False,expired=False)
    win=NS(hwnd=7,width=960,height=720)
    monkeypatch.setattr('mm_assist.safety.readonly.deny_input',lambda *a:None)
    monkeypatch.setattr(inputs,'check_abort',lambda:None)
    monkeypatch.setattr(inputs,'_guard_before_input',lambda *a,**k:None)
    monkeypatch.setattr(inputs,'_note_life_input_dispatched',lambda:None)
    monkeypatch.setattr(inputs,'_stamp_sendinput_heartbeat',lambda:None)
    monkeypatch.setattr('mm_assist.tool_repair.op_cancelled',lambda:state.cancel)
    monkeypatch.setattr('mm_assist.life_plan.live_test.record_input',lambda *a:None)
    def deadline(*a):
        if state.expired:raise RuntimeError('deadline')
    monkeypatch.setattr('mm_assist.life_plan.live_test.check_input_deadline',deadline)
    def lease(*a,**k):
        if not state.lease:raise RuntimeError('lease')
    monkeypatch.setattr('mm_assist.safety.lease.require_action',lease)
    monkeypatch.setattr(inputs,'is_foreground',lambda hwnd:state.focus)
    def geometry(*a):
        if state.resized:raise RuntimeError('resize')
        return win
    monkeypatch.setattr(inputs,'_refresh_same_client_size',geometry)
    monkeypatch.setattr(inputs.time,'monotonic',lambda:state.clock)
    monkeypatch.setattr(inputs.time,'sleep',lambda seconds:setattr(state,'clock',state.clock+seconds))
    def send(count,pointer,size):
        assert count==1 and size==ctypes.sizeof(inputs.INPUT)
        assert pointer._obj.type==1 and pointer._obj.u.ki.wVk==0x57
        state.events.append(pointer._obj.u.ki.dwFlags)
        return 1
    monkeypatch.setattr(ctypes.windll,'user32',NS(SendInput=send))
    return state,win


@pytest.mark.parametrize('end',['target','cancel','focus','lease','resize','deadline','error','timeout'])
def test_held_w_releases_before_return_or_any_interruption(held,end):
    state,win=held
    calls=[]
    def until():
        calls.append(True)
        if len(calls)<2:return False
        if end=='error':raise ValueError('read failed')
        if end in {'cancel','resize','deadline'}:setattr(state,{'cancel':'cancel','resize':'resized','deadline':'expired'}[end],True)
        if end=='focus':state.focus=False
        if end=='lease':state.lease=False
        return end=='target'
    if end=='target':inputs.press_vk(0x57,win=win,until=until,max_hold_s=.1)
    else:
        with pytest.raises((RuntimeError,ValueError)):
            inputs.press_vk(0x57,win=win,until=until,max_hold_s=.1)
    assert state.events==[0,2]


def test_target_found_before_keydown_never_holds_w(held):
    state,win=held
    inputs.press_vk(0x57,win=win,until=lambda:True)
    assert state.events==[]
