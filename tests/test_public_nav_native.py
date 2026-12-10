import copy
import json
from pathlib import Path

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.memory.readers.mmml_ui import select_buttons

FRAME = ClientGeometry((1440,1920))
CASES = [
    ('system_menu_role_profile','menu',(1333,266)),
    ('system_menu_bag_inventory','menu',(1453,266)),
    ('system_menu_craft_craft_hub','menu',(1573,266)),
    ('system_menu_x_main_hud','menu',(1862,89)),
    ('profile_life_tab_life_grid','profile_info',(96,720)),
    ('profile_close_main_hud','profile_info',(1862,58)),
    ('life_grid_close_main_hud','profile_life',(1862,58)),
    ('craft_hub_x_main_hud','hub_current',(1862,58)),
    ('craft_shell_x_main_hud','hub_current',(1862,58)),
    ('inventory_close_main_hud','inventory_close',(1862,58)),
]


def fact(name):
    root = Path(__file__).parent/'fixtures'
    if name == 'inventory_close':
        row=json.loads((root/'prefab_controls/inventory_close_20261207.json').read_text('utf-8'))
        return {'profile':'inventory','screen_size':[1920,1440],'buttons':{'關閉':row['hit']}}
    view=json.loads((root/'mmml_controls'/f'{name}.json').read_text('utf-8'))['fact']
    if name == 'menu':
        render=copy.deepcopy(view['render']);render['multiple_roots']=True
        view={**select_buttons(render),'profile':'menu'}
    return view


@pytest.fixture
def no_image_or_live_read(monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail('public native locator used image/OCR or implicitly read the current game')
    monkeypatch.setattr(ui_nav,'_match',forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',forbidden)


@pytest.mark.parametrize('edge_id,name,expected',CASES)
def test_public_locator_uses_recorded_native_geometry_without_legacy_roi(no_image_or_live_read,edge_id,name,expected):
    edge={'id':edge_id,'trigger':{'locator':{'roi':'invalid image ROI'}}}
    assert ui_nav.locate_edge(edge,FRAME,memory_view=fact(name))==expected


@pytest.mark.parametrize('edge_id,name,expected,fault',[
    pytest.param(*case,fault,id=f'{fault}-{case[0]}-{case[1]}-expected{i}')
    for fault in ('missing','wrong_profile','native_error') for i,case in enumerate(CASES)
    if fault!='native_error' or i==0
])
def test_native_failure_never_uses_image_or_current_live_game(no_image_or_live_read,edge_id,name,expected,fault):
    view=None if fault=='missing' else fact(name)
    if fault=='wrong_profile':view['profile']='unrelated_page'
    elif fault=='native_error':view['error']='snapshot_unready'
    assert ui_nav.locate_edge({'id':edge_id},FRAME,memory_view=view) is None


@pytest.mark.parametrize('skill,expected',[
    ('daily',(324,286)),('woodcut',(530,286)),('mine',(737,286)),
    ('herb',(943,286)),('shear',(1150,286)),('harvest',(1356,286)),
    ('hoe',(1562,286)),('insect',(1769,286)),('fish',(324,588)),
])
def test_all_recorded_skill_cells_use_memory_even_with_blank_pixels(no_image_or_live_read,skill,expected):
    assert ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'},FRAME,
        skill_id=skill,memory_view=fact('profile_life'))==expected


@pytest.mark.parametrize('fault',['missing','disabled','wrong_profile','native_error'])
def test_skill_cell_missing_fact_does_not_use_saved_picture(no_image_or_live_read,fault):
    view=None if fault=='missing' else fact('profile_life')
    if fault=='disabled':view['buttons']['採礦']['usable']=False
    elif fault=='wrong_profile':view['profile']='unrelated_page'
    elif fault=='native_error':view['error']='snapshot_unready'
    assert ui_nav.locate_edge({'id':'life_grid_skill_gather_detail'},FRAME,
        skill_id='mine',memory_view=view) is None
