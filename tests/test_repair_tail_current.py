"""2026-11-27: repair confirmation must finish end-dialog and goodbye."""
from native_geometry import synthetic_frame
import time
from types import SimpleNamespace

import pytest

from mm_assist.config import ROOT, AppConfig
from mm_assist.life_execute import repair_dialog as dialog
from mm_assist.memory.readers import ui_stack
from mm_assist.platform.window import WindowInfo
from mm_assist.safety import autofarm_gates as gates


def image(name):
    frame = synthetic_frame(ROOT / 'tests/fixtures/repair' / name)
    assert frame is not None
    return frame




@pytest.mark.parametrize('refuse', ['', 'end', 'goodbye'])
def test_confirmation_end_goodbye_hud_are_ordered_and_required(monkeypatch, refuse):
    frames = {'end': image('nerys_end_20261127.png'),
              'goodbye': image('nerys_after_end_dialog.png'),
              'hud': image('leave_dialog_hud_20261021.png')}
    state = SimpleNamespace(page='end', clock=100., events=[])
    win = WindowInfo(0, 'offline', 0, 0, 1920, 1431)
    gates.reset_stage_gates_for_tests()
    monkeypatch.setattr(dialog.time, 'monotonic', lambda: state.clock)
    monkeypatch.setattr(dialog.time, 'sleep', lambda s: setattr(state, 'clock', state.clock + s))
    monkeypatch.setattr('mm_assist.platform.window.focus_window', lambda *a, **kw: None)
    monkeypatch.setattr(dialog, 'refresh_window', lambda w: w)
    monkeypatch.setattr(dialog, '_peek_dialog_active', lambda: True)
    monkeypatch.setattr(dialog, '_snap_frame', lambda *a: (win, frames['end'], []))
    monkeypatch.setattr(dialog, '_repair_control_view', lambda w,profile='repair_equipped': object() if profile=='repair_equipped' else None)
    monkeypatch.setattr(dialog, 'click_full_repair_button',
                        lambda *a, **kw: state.events.append('equipped') or 'equipped')
    monkeypatch.setattr(dialog, 'click_confirm_repair', lambda *a, **kw: '修理')
    monkeypatch.setattr(dialog, '_grab_frame', lambda *a: (win, frames[state.page]))
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: SimpleNamespace(
        read=lambda **kw: ui_stack.UiStackSnap(names=['TutorialTooltipUIState'],
                                              ready=True, sampled_ts=time.time())))
    from synthetic_npc_keywords import install_keywords
    install_keywords(monkeypatch,shown=lambda:state.page=='end',end=True)
    from synthetic_hud_facts import install_hud
    install_hud(monkeypatch,visible=lambda:state.page=='hud',base=True)

    def click(w, x, y, **kw):
        page = state.page
        state.events.append(page)
        if refuse == page:
            return False
        if page == 'end':
            assert 1100 < x < 1180 and 1300 < y < 1380
            state.page = 'goodbye'
        elif page == 'goodbye':
            h, width = frames[page].shape[:2]
            assert (x, y) == (round(width * .5), round(h * .5))
            state.page = 'hud'
        else:
            pytest.fail('HUD verification must not click')
        return True

    from synthetic_goodbye import install_goodbye
    install_goodbye(monkeypatch, lambda: state.page == 'goodbye',
                    size=(frames['goodbye'].shape[1], frames['goodbye'].shape[0]))
    monkeypatch.setattr(dialog, 'refresh_window', lambda w: WindowInfo(w.hwnd, w.title, w.left, w.top,
        frames[state.page].shape[1], frames[state.page].shape[0]))
    monkeypatch.setattr(dialog, 'click_client', click)
    try:
        _, out = dialog.run_repair_dialog_chain(AppConfig(), win,
            lines=[], img=frames['end'],
            on_action_issued=lambda: state.events.append('confirm'),
            on_progress=lambda s: state.events.append(s))
        assert state.events[:3] == ['equipped', 'confirm', '⑤ 結束對話…']
        if refuse == 'end':
            assert not out['ok'] and out['stage'] == 'end'
            assert state.events[-1] == 'end' and state.page == 'end'
        else:
            assert state.events[3:5] == ['end', '⑥ 離開對話…']
            assert state.events[-1] == 'goodbye'
            assert out['ok'] is (not refuse)
            assert out['stage'] == ('leave_dialog' if refuse else 'done')
            assert out['dlg_left'] is (not refuse)
        assert state.events.count('confirm') == 1
        assert state.events.count('end') == 1
        assert gates._stage_counts['npc_end_dialog'] == (1 if refuse == 'goodbye' else 0)
    finally:
        gates.reset_stage_gates_for_tests()


def test_executor_forwards_tail_progress_and_action_fact(monkeypatch):
    from mm_assist.life_execute.repair import execute_repair

    events = []
    def chain(cfg, win, **kw):
        kw['on_action_issued']()
        kw['on_progress']('⑤ 結束對話…')
        kw['on_progress']('⑥ 離開對話…')
        return win, {'ok': True, 'dlg_left': True}

    monkeypatch.setattr(dialog, 'run_repair_dialog_chain', chain)
    monkeypatch.setattr('mm_assist.life_execute.repair.release_mouse_buttons', lambda: None)
    monkeypatch.setattr('mm_assist.life_execute.repair.one_click_repair',
        lambda cfg, win, **kw: kw['dialog_fn'](cfg, win))
    result = execute_repair(AppConfig(), None, on_progress=events.append,
                            on_action_issued=lambda: events.append('confirm'))
    assert result.ok and result.action_issued and result.status == 'done'
    assert events == ['confirm', '⑤ 結束對話…', '⑥ 離開對話…']
