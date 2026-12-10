import copy
import time
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import repair_dialog as repair
from mm_assist.memory.readers import ui_stack
from mm_assist.perception.ocr import OcrLine

WIN = NS(hwnd=123, width=1920, height=1440)
LINES = [OcrLine('修理', .99, [[100, 1080], [180, 1080], [180, 1120], [100, 1120]])]


@pytest.fixture
def keywords(monkeypatch):
    identity = {'pid': 77, 'birth': 'synthetic-npc-keywords'}
    data = {'profile': 'npc_keywords', 'present': True, 'game_pid': 77,
            'process_identity': identity, 'identity': [0x10000, 0x20000, 0x30000, 0x40000, 0x50000, 1, 0x60000],
            'models': ['修理'], 'screen_size': [1920, 1440],
            'buttons': {'修理': {'present': True, 'usable': True, 'rect': [1000, 600, 100, 40]}}}
    state = NS(data=data, fault='', reads=0, window_pid=77)
    class Reader:
        def read(self, **kwargs):
            state.reads += 1
            names = ['HudUIStepState']
            stamp = time.time() - (10 if state.fault == 'stale' else -10 if state.fault == 'future' else 0)
            if state.fault == 'covered' or (state.fault == 'changed_stack' and state.reads % 2 == 0):
                names.append('UnknownPopup')
            proc = {'pid': 77, 'birth': 'changed'} if state.fault == 'process' else identity
            return ui_stack.UiStackSnap(names=names, ready=state.fault != 'unready',
                sampled_ts=stamp, process_identity=proc, error='busy' if state.fault == 'error' else '')
        def read_dialogue_ui(self):
            return state.data
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', Reader)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda _: state.window_pid)
    return state


def test_repair_entry_uses_current_keyword_geometry_without_pixels(keywords, monkeypatch):
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('repair entry used image'))
    assert repair.locate_repair_entry_click(WIN, [], None) == (1050, 620, '修理')


def test_unverified_or_disabled_keyword_never_uses_ocr_coordinates(keywords):
    original = copy.deepcopy(keywords.data)
    for fault in ('stale', 'future', 'unready', 'error', 'covered', 'changed_stack', 'process', 'window', 'disabled', 'missing'):
        keywords.data = copy.deepcopy(original)
        keywords.fault = fault
        keywords.reads = 0
        keywords.window_pid = 88 if fault == 'window' else 77
        if fault == 'disabled':
            keywords.data['buttons']['修理']['usable'] = False
        elif fault == 'missing':
            keywords.data = None
        assert repair.locate_repair_entry_click(WIN, LINES, None) is None


def test_missing_native_entry_never_dispatches_text_or_neighbor_click(keywords, monkeypatch):
    import numpy as np
    frame = np.zeros((1440, 1920, 3), np.uint8)
    keywords.data = None
    clicks = []
    monkeypatch.setattr(repair, 'click_client', lambda _w, x, y, **k: clicks.append((x, y)))
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: None)
    monkeypatch.setattr(repair, '_repair_control_view', lambda *a: None)
    monkeypatch.setattr(repair, '_has_skip_dialog', lambda *a: False)
    monkeypatch.setattr(repair, '_peek_dialog_active', lambda: True)
    monkeypatch.setattr(repair, '_snap_frame', lambda *a, **k: (WIN, frame, LINES))
    monkeypatch.setattr(repair, 'refresh_window', lambda _: WIN)
    monkeypatch.setattr('mm_assist.platform.window.focus_window', lambda *a, **k: None)
    clock = [0.]
    monkeypatch.setattr(repair.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(repair.time, 'sleep', lambda n: clock.__setitem__(0, clock[0]+n))
    _, result = repair._repair_dialog_chain_once(None, WIN, lines=LINES, img=frame)
    assert not clicks and result['stage'] == 'entry' and not result['ok']


def test_repair_entry_input_refusal_does_not_advance_or_escape(keywords, monkeypatch):
    import numpy as np
    clicks = []
    monkeypatch.setattr(repair, '_repair_control_view', lambda *a: None)
    monkeypatch.setattr(repair, '_has_skip_dialog', lambda *a: False)
    monkeypatch.setattr(repair, '_peek_dialog_active', lambda: True)
    monkeypatch.setattr(repair, '_snap_frame', lambda *a, **k: pytest.fail('refused entry advanced'))
    monkeypatch.setattr(repair, 'click_client', lambda _w, x, y, **k: clicks.append((x, y)) or False)
    monkeypatch.setattr(repair, 'refresh_window', lambda _: WIN)
    monkeypatch.setattr('mm_assist.platform.window.focus_window', lambda *a, **k: None)
    monkeypatch.setattr(repair.time, 'sleep', lambda _: None)
    _, result = repair._repair_dialog_chain_once(None, WIN, lines=[], img=np.zeros((1440,1920,3),np.uint8))
    assert not result['ok'] and result['stage'] == 'entry'
    assert clicks == [(1050, 620)]


def test_cancel_during_entry_model_read_never_dispatches(keywords, monkeypatch):
    import numpy as np
    stopped, reads, clicks = [False], [0], []
    factory = ui_stack.shared_ui_stack_reader
    def reader():
        current = factory()
        read = current.read_dialogue_ui
        def model():
            reads[0] += 1
            if reads[0] == 2:
                stopped[0] = True
            return read()
        current.read_dialogue_ui = model
        return current
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', reader)
    monkeypatch.setattr(repair, 'op_cancelled', lambda: stopped[0])
    monkeypatch.setattr(repair, '_repair_control_view', lambda *a: None)
    monkeypatch.setattr(repair, '_has_skip_dialog', lambda *a: False)
    monkeypatch.setattr(repair, '_peek_dialog_active', lambda: True)
    monkeypatch.setattr(repair, '_snap_frame', lambda *a, **k: pytest.fail('cancelled entry advanced'))
    monkeypatch.setattr(repair, 'click_client', lambda *a, **k: clicks.append(a) or True)
    monkeypatch.setattr(repair, 'refresh_window', lambda _: WIN)
    monkeypatch.setattr('mm_assist.platform.window.focus_window', lambda *a, **k: None)
    monkeypatch.setattr(repair.time, 'sleep', lambda _: None)
    _, result = repair._repair_dialog_chain_once(None, WIN, lines=[], img=np.zeros((1440,1920,3),np.uint8))
    assert not clicks and result['stage'] == 'cancel' and not result['ok']


def test_native_dialog_chain_starts_without_image_assets(tmp_path, monkeypatch):
    monkeypatch.setattr(repair, 'ROOT', tmp_path)
    calls=[]
    monkeypatch.setattr(repair,'_repair_dialog_chain_once',lambda cfg,win,**kw:calls.append(win) or (win,{'ok':True}))
    assert repair.run_repair_dialog_chain(None,WIN)==(WIN,{'ok':True}) and calls==[WIN]
