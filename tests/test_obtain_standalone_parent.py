import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.facility_ui import _config


@pytest.mark.parametrize('fault', ['', 'foreign_parent', 'duplicate', 'stale', 'unready'])
def test_captured_obtain_without_hub_parent_retains_exact_stack_gate(fault):
    raw = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/obtain_standalone_20261207.json').read_text('utf8'))
    view = NS(ui_stack_names=copy.deepcopy(raw['before_names']), ui_stack_ready=True,
              ui_stack_ts=time.time(), mmml_view=raw['candidate_fact'])
    actual = sorted(n for n in view.ui_stack_names if n.endswith('UIInstance') and n != 'HowToGetSelectUIInstance')
    assert actual in [sorted(p) for p in _config()['profiles']['obtain']['parent_sets']]
    if fault == 'foreign_parent': view.ui_stack_names.append('CraftingFacilityPopupUIInstance')
    elif fault == 'duplicate': view.ui_stack_names.append('HowToGetSelectUIInstance')
    elif fault == 'stale': view.ui_stack_ts -= 5
    elif fault == 'unready': view.ui_stack_ready = False
    marker = node_inspect._marker_view(view)
    assert bool(marker) is (not fault)
    if not fault:
        assert node_inspect.compute_inspect(None, view=view, client_size=(1920,1440))['node'] == 'obtain_method:茶葉'
