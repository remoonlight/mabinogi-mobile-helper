from native_geometry import synthetic_frame
import json
from pathlib import Path

import pytest

from mm_assist.config import ROOT
from mm_assist.perception import sap_sense


@pytest.mark.parametrize('control,page', [
    ('recipe_choice', 'list'), ('ingredient', 'recipe'),
    ('obtain_link', 'card'), ('woodcut', 'obtain'),
])
def test_registered_pixels_cannot_replace_missing_native_fact(control, page):
    frame = synthetic_frame(ROOT / 'tests/fixtures/process_stance/sap_softwood_20261126' / (page + '.png'))
    assert frame is not None
    assert sap_sense.locate(frame, control) is None


def test_wrong_obtain_material_cannot_authorize_sap_woodcut():
    from mm_assist.life_plan.game_stop import ClientGeometry
    from mm_assist.memory.readers.mmml_ui import select_buttons

    source = json.loads((Path(__file__).parent / 'fixtures/mmml_controls/obtain.json').read_text('utf8'))
    render = source['render']
    render['fullscreen_roots'] = ['MMMLTemplateElement', 'MMMLNonDrawingGraphicElement']
    fact = {**select_buttons(render), 'profile': 'obtain', 'item_name': '煤炭'}
    assert sap_sense.locate(ClientGeometry((1440, 1920)), 'woodcut', memory_view=fact) is None
