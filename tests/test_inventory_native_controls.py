import copy

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_plan.node_inspect import locate_spot
from mm_assist.perception import insect_obtain_sense as insects, inventory_sense as inventory
from synthetic_insect_facts import recipe_material

FRAME = ClientGeometry((720, 960))


@pytest.fixture(autouse=True)
def forbid_pixels(monkeypatch):
    monkeypatch.setattr('mm_assist.platform.match.match_template',
        lambda *a, **k: pytest.fail('native controls used pixels'))


def native_inventory(category=3):
    return {'profile': 'inventory', 'screen_size': [1920, 1440], 'category': category,
            'buttons': {label: {'present': True, 'usable': True, 'rect': rect}
                        for label, rect in {'分页:道具': [1400, 1300, 80, 40],
                                            '獨角仙': [1000, 400, 80, 40],
                                            '滴答螢火蟲': [1200, 600, 80, 40],
                                            '樹液': [400, 200, 80, 40],
                                            '煤炭': [600, 200, 80, 40]}.items()}}


def test_props_tab_and_selected_category_use_native_controls():
    native = native_inventory()
    assert inventory.locate_props_tab(FRAME, memory_view=native) == (720, 660)
    assert inventory.props_tab_selected(FRAME, memory_view=native)
    native['category'] = 0
    assert not inventory.props_tab_selected(FRAME, memory_view=native)
    assert inventory.locate_props_tab(FRAME, memory_view=native) == (720, 660)


@pytest.mark.parametrize('change', ['missing', 'wrong_profile', 'disabled', 'offscreen', 'aspect'])
def test_props_tab_never_infers_native_state_from_pixels(change):
    native = native_inventory()
    if change == 'missing':
        native = None
    elif change == 'wrong_profile':
        native['profile'] = 'craft'
    elif change == 'disabled':
        native['buttons']['分页:道具']['usable'] = False
    elif change == 'offscreen':
        native['buttons']['分页:道具']['rect'][0] = 2000
    else:
        native['screen_size'] = [1920, 1080]
    assert inventory.locate_props_tab(FRAME, memory_view=native) is None
    assert not inventory.props_tab_selected(FRAME, memory_view=native)
    if change == 'missing':
        assert inventory.locate_props_tab(None) is None


@pytest.mark.parametrize('mat,xy', [('獨角仙', (520, 210)), ('滴答螢火蟲', (620, 310))])
def test_inventory_material_matches_current_native_item(mat, xy):
    native = native_inventory()
    assert insects.material_xy(FRAME, mat, inventory=True, memory_view=native) == xy
    assert locate_spot('inventory', mat, FRAME, memory_view=native) == xy
    assert locate_spot('inventory', '道具', FRAME, memory_view=native) == (720, 660)
    other = copy.deepcopy(native)
    other['category'] = 0
    assert insects.material_xy(FRAME, mat, inventory=True, memory_view=other) is None
    native['buttons'][mat]['usable'] = False
    assert insects.material_xy(FRAME, mat, inventory=True, memory_view=native) is None


@pytest.mark.parametrize('inventory_mode', [True, False])
def test_material_without_current_native_facts_never_matches_image(monkeypatch, inventory_mode):
    def forbidden(*args, **kwargs):
        pytest.fail('material image fallback')
    monkeypatch.setattr(insects, 'locate', forbidden)
    assert insects.material_xy(FRAME, '獨角仙', inventory=inventory_mode) is None


@pytest.mark.parametrize('change', ['missing', 'wrong_profile', 'aspect'])
def test_scroll_landmark_requires_current_native_page_and_dimensions(monkeypatch, change):
    native = {'profile': 'craft', 'texts': ['道具'], 'screen_size': [1920, 1440],
              'buttons': {'高級繃帶': {'present': True, 'usable': True, 'rect': [1000, 600, 80, 40]}}}
    if change == 'missing':
        native = None
    elif change == 'wrong_profile':
        native['profile'] = 'inventory'
    else:
        native['screen_size'] = [1920, 1080]
    monkeypatch.setattr(insects, 'locate', lambda *a, **k: pytest.fail('scroll landmark used image'))
    assert insects.items_down_anchor(FRAME, memory_view=native) is None
    assert insects.items_down_points(FRAME, memory_view=native) is None


@pytest.mark.parametrize('mat', ['獨角仙', '滴答螢火蟲'])
def test_recipe_material_uses_bound_native_control_and_rejects_other_recipe(mat):
    native = recipe_material(mat, (520, 210), (960, 720))
    assert insects.material_xy(FRAME, mat, inventory=False, memory_view=native) == (520, 210)
    other = '獨角仙' if mat == '滴答螢火蟲' else '滴答螢火蟲'
    assert insects.material_xy(FRAME, other, inventory=False, memory_view=native) is None


@pytest.mark.parametrize('mat,x', [('樹液', 220), ('煤炭', 320)])
def test_inventory_common_material_never_uses_ocr_without_current_model(monkeypatch, mat, x):
    from mm_assist.life_plan import node_inspect
    native = native_inventory()
    assert locate_spot('inventory', mat, FRAME, memory_view=native) == (x, 110)
    assert locate_spot('inventory', mat, FRAME) is None
    native['buttons'][mat]['usable'] = False
    assert locate_spot('inventory', mat, FRAME, memory_view=native) is None
