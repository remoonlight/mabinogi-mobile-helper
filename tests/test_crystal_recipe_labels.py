import copy
import json
from pathlib import Path

import pytest
from mm_assist.life_plan.game_stop import ClientGeometry

from mm_assist.life_execute import ui_nav
from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS
from mm_assist.perception import process_sense


@pytest.fixture
def current_listing(monkeypatch):
    monkeypatch.setattr('mm_assist.platform.match.match_template',
        lambda *a, **kw: pytest.fail('crystal recipe used image matching'))
    path = Path(__file__).parent / 'fixtures/mmml_controls/crystal_facility_20261207.json'
    return json.loads(path.read_text('utf8'))['fact']


@pytest.mark.parametrize('recipe,material', CRYSTAL_VARIANTS.items())
@pytest.mark.parametrize('native_only', [False, True])
def test_crystal_list_uses_exact_published_button(current_listing, recipe, material, native_only):
    label = f'{recipe}({material})'
    button = current_listing['named_buttons'][label]
    x, y, w, h = button['rect']
    edge = {'id': 'facility_open_recipe', 'from': 'facility', 'to': 'facility_recipe'}
    actual = ui_nav.locate_edge(edge, ClientGeometry((1440, 1920)),
        facility='medicine', item_name=recipe, memory_view=current_listing, native_only=native_only)
    sw, sh = current_listing['screen_size']
    assert actual == (round((x + w / 2) * 1920 / sw), round((y + h / 2) * 1440 / sh))


@pytest.mark.parametrize('recipe,material', CRYSTAL_VARIANTS.items())
def test_recipe_locator_and_detail_identity_keep_distinct_names(current_listing, recipe, material):
    frame = ClientGeometry((1440, 1920))
    hit = process_sense.locate_process_recipe(frame, facility='medicine', name=recipe,
        memory_view=current_listing)
    assert hit['ok'] and hit['click_client']
    row = process_sense._find_recipe('medicine', recipe)
    assert row['label'] == recipe


@pytest.mark.parametrize('bad', ['missing', 'disabled'])
@pytest.mark.parametrize('native_only', [False, True])
def test_crystal_list_rejects_unavailable_full_label_even_with_short_label(current_listing, bad, native_only):
    recipe, material = next(iter(CRYSTAL_VARIANTS.items()))
    label = f'{recipe}({material})'
    original = current_listing['named_buttons'][label]
    current_listing['named_buttons'][recipe] = copy.deepcopy(original)
    if bad == 'missing':
        del current_listing['named_buttons'][label]
    else:
        current_listing['named_buttons'][label]['usable'] = False
    edge = {'id': 'facility_open_recipe', 'from': 'facility', 'to': 'facility_recipe'}
    assert ui_nav.locate_edge(edge, ClientGeometry((1440, 1920)),
        facility='medicine', item_name=recipe, memory_view=current_listing, native_only=native_only) is None
