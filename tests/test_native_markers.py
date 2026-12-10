
import copy,json,time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import node_inspect as inspect
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers.mmml_ui import select_buttons

FOLDER=Path(__file__).parent/'fixtures'
CARDS=json.loads((FOLDER/'living_skill/native_cards_20261206.json').read_text('utf8'))
SIZE=(1920,1440)


def view(fact,detail=False):
    return NS(mmml_view=fact,ui_stack_names=['NewProfileUIInstance','LivingSkillUIInstance']+
              (['DetailCardUIInstance'] if detail else []),ui_stack_ready=True,ui_stack_ts=time.time(),ui_stack_error='')


def forbid_pixels(monkeypatch):
    def forbidden(*a,**k):pytest.fail('native marker requested pixels/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)


@pytest.mark.parametrize('sid',tuple(CARDS))
def test_actual_native_rows_and_detail_markers_need_no_capture(monkeypatch,sid):
    forbid_pixels(monkeypatch)
    fact=json.loads((FOLDER/'living_skill'/f'{sid}.json').read_text('utf8'))['fact']
    label,button=next(iter(fact['buttons'].items()));x,y,w,h=button['rect']
    result=inspect.compute_inspect(None,spot=label,view=view(fact),client_size=SIZE)
    assert result['node']=='gather_skill:'+sid and result['xy']==(round(x+w/2),round(y+h/2))
    card=CARDS[sid]
    result=inspect.compute_inspect(None,spot='寻找附近',view=view(card['fact'],True),client_size=SIZE)
    assert result['xy']==tuple(card['click_client']) and result['marker_mem']
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0


@pytest.mark.parametrize('fixture,profile,node,spot,expected',[
    ('menu','menu','system_menu','角色',(1333,266)),
    ('profile_info','profile','profile','生活技能 Tab',(96,720)),
    ('profile_life','profile','life_grid','採礦',(737,286)),
    ('hub','hub','craft_hub','制作',(96,847)),
])
def test_registered_mmml_markers_use_the_same_native_geometry(monkeypatch,fixture,profile,node,spot,expected):
    forbid_pixels(monkeypatch)
    raw=json.loads((FOLDER/'mmml_controls'/f'{fixture}.json').read_text('utf8'))['fact']
    render=raw['render']
    if profile=='menu':render['multiple_roots']=True
    native=select_buttons(render);native['profile']=profile
    assert inspect.locate_spot(node,spot,None,memory_view=native,client_size=SIZE)==expected


def test_recipe_material_marker_uses_the_registered_event_and_label(monkeypatch):
    forbid_pixels(monkeypatch)
    native=json.loads((FOLDER/'mmml_controls/recipe_material_sap_uncovered_20261206.json').read_text('utf8'))['fact']
    assert inspect.locate_spot('facility:wood:柔軟木材','樹液',None,memory_view=native,client_size=SIZE)==(1603,1112)


def test_generic_facility_material_edge_uses_the_current_native_event(monkeypatch):
    from mm_assist.life_execute import ui_nav
    forbid_pixels(monkeypatch)
    native=json.loads((FOLDER/'mmml_controls/recipe_material_sap_uncovered_20261206.json').read_text('utf8'))['fact']
    image=ClientGeometry((1440,1920))
    edge={'id':'facility_item_item_info','from':'facility','to':'item_info'}
    assert ui_nav.locate_edge(edge,image,facility='wood',item_name='樹液',memory_view=native)==(1603,1112)


def test_native_item_markers_require_visible_complete_unique_names(monkeypatch):
    forbid_pixels(monkeypatch)
    native=json.loads((FOLDER/'living_skill/woodcut.json').read_text('utf8'))['fact']
    label=next(iter(native['buttons']));last=next(reversed(native['buttons']))
    assert inspect.locate_spot('gather_skill:woodcut',last,None,memory_view=native,client_size=SIZE)
    assert inspect.locate_spot('gather_skill:woodcut',label[:1],None,memory_view=native,client_size=SIZE) is None
    hidden=next(name for name in native['models'] if name not in native['buttons'])
    assert inspect.locate_spot('gather_skill:woodcut',hidden,None,memory_view=native,client_size=SIZE) is None
    alternative=label.translate(str.maketrans('樹','树'))
    assert alternative!=label
    native['buttons'][alternative]=copy.deepcopy(native['buttons'][label])
    assert inspect.locate_spot('gather_skill:woodcut',label,None,memory_view=native,client_size=SIZE) is None


def test_all_six_facility_cards_and_crafting_tabs_have_native_markers(monkeypatch):
    from mm_assist.life_execute import ui_nav
    forbid_pixels(monkeypatch)
    raw=json.loads((FOLDER/'mmml_controls/hub.json').read_text('utf8'))['fact']
    native=select_buttons(raw['render']);native['profile']='hub';image=ClientGeometry((1440,1920))
    points=[]
    for fid,label in (('metal','金屬加工'),('wood','木材加工'),('leather','皮革加工'),
                      ('cloth','布料加工'),('medicine','藥品加工'),('food','食材加工')):
        point=inspect.locate_spot('craft_hub',label,None,memory_view=native,client_size=SIZE)
        assert point==ui_nav.locate_edge({'id':'craft_hub_card_facility'},image,facility=fid,memory_view=native)
        points.append(point)
    assert len(set(points))==6 and all(points)


@pytest.mark.parametrize('fault',['disabled','outside','wrong_skill','wrong_item','size','unknown'])
def test_invalid_native_markers_never_use_pixels(monkeypatch,fault):
    forbid_pixels(monkeypatch);fact=copy.deepcopy(CARDS['insect']['fact']);size=SIZE;spot='寻找附近'
    if fault=='disabled':fact['buttons']['尋找附近位置']['usable']=False
    elif fault=='outside':fact['buttons']['尋找附近位置']['rect'][0]=3000
    elif fault=='wrong_skill':fact['profile']='skill'
    elif fault=='wrong_item':fact['item_name']='其他物品'
    elif fault=='size':size=(1920,1080)
    else:spot='不存在的按钮'
    assert inspect.locate_spot('gather_detail:光群',spot,None,memory_view=fact,client_size=size) is None
