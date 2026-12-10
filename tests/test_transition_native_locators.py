import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.benchmarks import transition_accept as tool
from mm_assist.memory.readers import ui_stack

FRAME = NS(shape=(1200,1600,3),size=1600*1200*3)
MANIFEST = tool.load_manifest()


@pytest.fixture
def pixels(monkeypatch):
    calls = []
    def match(*args, **kwargs):
        calls.append(args)
        return NS(cx=777, cy=55, score=1.0)
    monkeypatch.setattr('mm_assist.platform.match.match_template', match)
    return calls


@pytest.fixture
def profile(monkeypatch):
    facts = [json.loads((Path(__file__).parent/'fixtures/mmml_controls'/f'{name}.json').read_text('utf-8'))['fact']
             for name in ('profile_info', 'profile_life')]
    state = NS(category=0, native=copy.deepcopy(facts[0]), ready=True, age=0, process_mismatch=False)
    class Reader:
        _h = 1
        def read(self, **kw):
            identity = copy.deepcopy(state.native['process_identity'])
            if state.process_mismatch:
                identity['pid'] += 1
            return ui_stack.UiStackSnap(names=['NewProfileUIInstance'], ready=state.ready,
                sampled_ts=time.time()-state.age, process_identity=identity, profile_category=state.category,
                profile_identity=tuple(state.native['identity'][1:3]))
        def read_mmml_ui(self, *args):
            return copy.deepcopy(state.native)
    reader = Reader()
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    state.life = facts[1]
    return state


@pytest.mark.parametrize('edge_id', list(MANIFEST['edges']))
def test_registered_locator_plan_uses_native_contract_without_asset_lookup(tmp_path, edge_id):
    loc = tool.resolve_locator(edge_id, skill='mine', manifest=MANIFEST, root=tmp_path)
    assert loc == {'edge_id':edge_id,'skill_id':'mine','kind':'native_edge','resolved':True}
    assert tool.require_allowed_edge(tool.load_ui_transition_graph(),edge_id)['id'] == edge_id


@pytest.mark.parametrize('edge_id', ['system_menu_x_main_hud'])
def test_close_requires_native_page_even_if_image_match_would_succeed(monkeypatch, pixels, edge_id):
    monkeypatch.setattr(tool, '_native_observation', lambda frame: None)
    loc = tool.resolve_locator(edge_id, skill='mine', manifest=MANIFEST)
    result = tool.locate_click_point(loc, FRAME)
    assert not result['accepted'] and result['click'] is None
    assert result['status'] == 'native_page_pending' and pixels == []


@pytest.mark.parametrize('category,edge_id', [(0, 'profile_close_main_hud'), (2, 'life_grid_close_main_hud')])
def test_recorded_profile_close_uses_real_native_resolver_and_geometry(profile, pixels, category, edge_id):
    if category == 2:
        profile.native = copy.deepcopy(profile.life)
        profile.category = 2
    loc = tool.resolve_locator(edge_id, skill='mine', manifest=MANIFEST)
    result = tool.locate_click_point(loc, FRAME, screen_origin=(10,20))
    assert result['accepted'] and result['status'] == 'memory'
    assert result['click'] == {'client': [1552,48], 'screen': [1562,68]}
    assert pixels == []


@pytest.mark.parametrize('fault', ['missing', 'disabled', 'unready', 'stale', 'process'])
def test_close_never_uses_positive_image_or_fixed_coordinates_when_native_fails(profile, pixels, fault):
    if fault == 'missing':
        profile.native['buttons'].pop('關閉')
    elif fault == 'disabled':
        profile.native['buttons']['關閉']['usable'] = False
    elif fault == 'unready':
        profile.ready = False
    elif fault == 'stale':
        profile.age = 10
    else:
        profile.process_mismatch = True
    loc = tool.resolve_locator('profile_close_main_hud', skill='mine', manifest=MANIFEST)
    loc['fallback_client_px'] = dict(x=50, y=60, w=20, h=20)
    result = tool.locate_click_point(loc, FRAME)
    assert not result['accepted'] and result['click'] is None and pixels == []


@pytest.mark.parametrize('skill', sorted(tool.ALLOWED_SKILLS))
def test_all_nine_recorded_skill_buttons_reach_native_locator(profile, pixels, skill):
    profile.native = copy.deepcopy(profile.life)
    profile.category = 2
    loc = tool.resolve_locator('life_grid_skill_gather_detail', skill=skill, manifest=MANIFEST)
    result = tool.locate_click_point(loc, FRAME)
    assert result['accepted'] and result['status'] == 'memory' and pixels == []
    expected = {'daily':[270,238], 'woodcut':[442,238], 'mine':[614,238],
                'herb':[786,238], 'shear':[958,238], 'harvest':[1130,238],
                'hoe':[1302,238], 'insect':[1474,238], 'fish':[270,490]}
    assert result['click']['client'] == expected[skill]


@pytest.mark.parametrize('edge_id', [None, 'not_registered', 'main_hud_avatar_profile'])
def test_unregistered_or_forbidden_edge_cannot_use_arbitrary_template(monkeypatch, pixels, edge_id):
    monkeypatch.setattr(tool, '_native_observation', lambda frame: pytest.fail('invalid edge read current game'))
    result = tool.locate_click_point({'edge_id':edge_id, 'kind':'template',
        'template_path':'knowledge/templates/menu/icon_character.png',
        'fallback_client_px':dict(x=50, y=60, w=20, h=20)}, FRAME)
    assert not result['accepted'] and result['click'] is None
    assert result['status'] == 'native_edge_required' and pixels == []


@pytest.mark.parametrize('edge_id,node,label', [
    ('gather_detail_close_life_grid','gather_detail','關閉'),
    ('craft_items_back_craft_make','craft_items','返回'),
])
def test_declared_close_and_back_facts_use_registered_control_label(monkeypatch, pixels, edge_id, node, label):
    native = {'screen_size':[1600,1200], 'buttons':{label:{'present':True,'usable':True,'rect':[100,200,40,20]}}}
    monkeypatch.setattr(tool, '_native_observation', lambda frame: NS(node=node,mmml_view=native))
    result = tool.locate_click_point({'edge_id':edge_id}, FRAME)
    assert result['accepted'] and result['click']['client'] == [120,210]
    assert pixels == []
