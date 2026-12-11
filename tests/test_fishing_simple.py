from copy import deepcopy

import pytest

from mm_assist.life_plan import fishing_runtime as runtime
from test_fishing_runtime import fact, session

NATIVE_DISPATCH = runtime._dispatch

def test_first_confirmed_idle_seeks_and_releases_before_clicking_rod(session, monkeypatch):
    events = []
    def seek(*a, **k):
        events.extend(('drag', 'release'))
        session.reader.current = fact()
        return deepcopy(session.reader.current)
    monkeypatch.setattr(runtime, '_seek_cast_with_drag', seek)
    monkeypatch.setattr(runtime, '_dispatch', lambda *a, **k: events.append(a[3]) or True)
    state = session.tick(fact(button=4))
    assert events == ['drag', 'release', 'cast'] and state.fishing.pending == 'cast'
    assert not hasattr(runtime, '_navigate') and not hasattr(runtime, 'highest_fishery')


@pytest.mark.parametrize('mode', ['auto', 'focused_popup', 'leisure_popup'])
def test_mode_controls_are_never_clicked_or_confirmed(session, mode):
    row = fact(phase=1, button=1, auto=mode == 'auto')
    row['buttons']['mode'] = {'usable': True}
    if mode != 'auto':row['popup'] = {'target_focused': mode == 'focused_popup', 'buttons': {}}
    for _ in range(3):state = session.tick(row)
    assert state.running and not session.actions and not session.walks


@pytest.mark.parametrize('action', ['mode', 'confirm', 'cancel'])
def test_dispatch_rejects_removed_mode_actions_without_input(session, action):
    with pytest.raises(ValueError, match='仅允许'):
        NATIVE_DISPATCH(session.reader, session.win, fact(), action, cancelled=lambda: False)
