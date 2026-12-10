import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_execute.ui_logic import resolve_navigation
from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.ui_stack import UiStackSnap
from test_native_recipe_page import current_view


def captured_view(kind):
    if kind != 'current':
        return current_view(kind)
    raw = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/facility_native_dimensions_20261207.json').read_text('utf8'))
    return NS(ui_stack_names=raw['ui_stack_names'], ui_stack_ready=True,
              ui_stack_ts=time.time(), mmml_view=raw['mmml_view'])


@pytest.mark.parametrize('kind', ['facility', 'recipe', 'current'])
def test_native_process_without_pixels_keeps_current_client_dimensions(monkeypatch, kind):
    view = captured_view(kind)
    def forbidden(*a, **k):
        pytest.fail('native process requested image or OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    result = node_inspect.compute_inspect(None, view=view, client_size=(1920, 1440))
    expected = 'facility:metal:合金鋼錠' if kind == 'recipe' else 'facility:metal'
    assert result['node'] == expected and result['process_mem']
    assert result['cost']['tpl_n'] == result['cost']['ocr_n'] == 0
    identity = view.mmml_view.setdefault('process_identity', {'pid': 123})
    def read(**k):
        return UiStackSnap(names=view.ui_stack_names, ready=True,
                           sampled_ts=time.time(), process_identity=identity)
    reader = NS(_h=1, read=read, read_mmml_ui=lambda _: copy.deepcopy(view.mmml_view))
    where = resolve_navigation(np.zeros((1440, 1920, 3), np.uint8), reader=reader, native_only=True)
    assert where.node == expected and where.source == 'direct+mem'


@pytest.mark.parametrize('fault', ['missing_size', 'wrong_ratio', 'half_window', 'bool_size',
                                  'stale', 'foreign_parent', 'wrong_root', 'identity_changed'])
def test_native_process_dimensions_preserve_rejection_gates(fault):
    view = captured_view('facility')
    size = (1920, 1440)
    if fault == 'missing_size': size = None
    elif fault == 'wrong_ratio': size = (1920, 1080)
    elif fault == 'half_window': size = (100, 1440)
    elif fault == 'bool_size': size = (True, 1440)
    elif fault == 'stale': view.ui_stack_ts -= 5
    elif fault == 'foreign_parent': view.ui_stack_names.append('UnknownPopup')
    elif fault == 'wrong_root': view.mmml_view['view_root'][0] += 1
    if fault == 'identity_changed':
        identity = {'pid': 123}
        view.mmml_view['process_identity'] = {'pid': 456}
        reader = NS(_h=1, read=lambda **k: UiStackSnap(names=view.ui_stack_names, ready=True,
            sampled_ts=time.time(), process_identity=identity),
            read_mmml_ui=lambda _: copy.deepcopy(view.mmml_view))
        assert resolve_navigation(np.zeros((1440, 1920, 3), np.uint8), reader=reader, native_only=True).node == 'unknown'
    else:
        assert node_inspect.compute_inspect(None, view=view, client_size=size)['node'] == ''
