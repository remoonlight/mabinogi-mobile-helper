import copy
import time

import numpy as np
import pytest

from mm_assist.life_execute.ui_logic import UiWhere
from mm_assist.life_execute.ui_recover import recover_once


@pytest.mark.parametrize('fault', ['none', 'disabled', 'missing', 'wrong_profile', 'stale', 'unready', 'blocked', 'busy'])
def test_unknown_stop_can_close_only_current_native_inventory(monkeypatch, fault):
    frame = np.zeros((1440, 1920, 3), np.uint8)
    native = {'profile': 'inventory', 'src': 'unity_collection', 'screen_size': [1920, 1440],
              'buttons': {'關閉': {'present': True, 'usable': True, 'rect': [1800, 20, 80, 80]}}}
    if fault == 'disabled':native['buttons']['關閉']['usable'] = False
    if fault == 'missing':native['buttons'].clear()
    if fault == 'wrong_profile':native['profile'] = 'skill'
    clicks = []
    def resolve(image):
        if clicks:
            return UiWhere('main_hud', 0, 0, 0, 'direct+mem', stack_ready=True,
                stack_sampled_ts=time.time(), mmml_view={'profile': 'hud'})
        return UiWhere('inventory', None, None, 1 if fault == 'busy' else None, 'direct+mem',
            stack_ready=fault != 'unready', stack_sampled_ts=time.time()-(20 if fault == 'stale' else 0),
            stack_names=['ClickShieldUIState'] if fault == 'blocked' else ['EquipmentInventoryUIInstance'],
            mmml_view=copy.deepcopy(native))
    monkeypatch.setattr('mm_assist.life_execute.ui_nav._verify_late_edges', lambda *a, **k: None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    result = recover_once('btn_unstable', native_only=True, grab=lambda: frame, resolve=resolve,
        click=lambda *xy: clicks.append(xy) or True, sleep_fn=lambda _: None,
        press_esc=lambda: pytest.fail('unknown stp must not authorize Esc'))
    assert result['ok'] == (fault == 'none')
    assert clicks == ([(1840, 60)] if fault == 'none' else [])
    if fault == 'none':assert result['action'] == 'close_inventory' and not result['esc_sent']


@pytest.mark.parametrize('after_page', ['inventory', 'unknown_hud'])
def test_inventory_close_waits_for_independent_idle_hud_and_never_reclicks(monkeypatch, after_page):
    frame = np.zeros((1440, 1920, 3), np.uint8);clicks = []
    def resolve(image):
        if clicks and after_page == 'unknown_hud':
            return UiWhere('main_hud', 0, 0, None, 'direct+mem', stack_ready=True,
                stack_sampled_ts=time.time(), mmml_view={'profile': 'hud'})
        native = {'profile': 'inventory', 'src': 'unity_collection', 'screen_size': [1920, 1440],
                  'buttons': {'關閉': {'present': True, 'usable': True, 'rect': [1800, 20, 80, 80]}}}
        return UiWhere('inventory', None, None, None, 'direct+mem', stack_ready=True,
            stack_sampled_ts=time.time(), mmml_view=native)
    monkeypatch.setattr('mm_assist.life_execute.ui_nav._verify_late_edges', lambda *a, **k: None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    options = dict(native_only=True, grab=lambda: frame, resolve=resolve,
        click=lambda *xy: clicks.append(xy) or True, sleep_fn=lambda _: None,
        press_esc=lambda: pytest.fail('unexpected Esc'))
    first = recover_once('btn_unstable', **options)
    assert not first['ok'] and first['waiting'] and len(clicks) == 1
    second = recover_once('btn_unstable', after_input_at=first['sent_at'], **options)
    assert not second['ok'] and second['waiting'] and len(clicks) == 1
