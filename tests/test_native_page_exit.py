import pytest

from mm_assist.config import AppConfig
from mm_assist.jobs.transitions import load_ui_transition_graph
from mm_assist.life_execute import ui_act,ui_logic,ui_nav
from mm_assist.nav import map_atlas
from test_cash_shop_native import shop,read_shop,install
from test_ingredient_guide_native import model as guide_model,read_model as read_guide
from test_pre_map_pages_native import scene,page,controls
from test_stella_overlay_native import model as stella_model,read_model as read_stella


PAGES=[('system_menu','menu',None),('profile:info','profile',None),('life_grid','profile',None),
       ('gather_skill:mine','skill','life_grid'),('gather_detail:煤炭礦脈','skill_detail','life_grid'),
       ('item_info:煤炭','item_card','inventory')]


@pytest.mark.parametrize('node,profile,parent',PAGES)
def test_pre_map_native_pages_follow_only_return_edges(scene,node,profile,parent):
    s=scene;s.pages=[page(node,controls(profile))]
    if parent:s.pages.append(page(parent,controls('profile' if parent=='life_grid' else 'inventory')))
    s.pages.append(page('main_hud'))
    map_atlas.dismiss_pre_map_blockers(AppConfig(),s.win)
    assert [row[1:] for row in s.clicks]==[(1862,58)]*(2 if parent else 1)
    assert s.reads==[node,*([parent] if parent else []),'main_hud']
    assert s.grabs==len(s.clicks)+1


@pytest.mark.parametrize('node,profile,parent',PAGES)
def test_identified_page_with_missing_native_return_does_not_try_ocr(scene,node,profile,parent):
    s=scene;s.pages=[page(node)]
    map_atlas.dismiss_pre_map_blockers(AppConfig(),s.win)
    assert s.clicks==[] and s.reads==[node] and s.grabs==1


@pytest.mark.parametrize('name',['cash_shop','stack:CashShopUIState'])
def test_shop_current_and_legacy_names_resolve_the_same_native_close_edge(name):
    assert ui_logic.graph_node(name)=='cash_shop'
    path=ui_nav.path_edges(name,'main_hud')
    assert len(path)==1 and path[0]['id']=='cash_shop_close_main_hud'
    assert path[0]['from']=='cash_shop'


def test_native_shop_and_guide_are_registered_graph_nodes_without_inheriting_image_acceptance():
    graph=load_ui_transition_graph();nodes={n['id'] for n in graph['nodes']}
    assert {'cash_shop','ingredient_guide','stack:CashShopUIState'}<=nodes
    edge=next(e for e in graph['edges'] if e['id']=='cash_shop_close_main_hud')
    assert edge['evidence']['status']=='unverified' and edge['evidence']['params_ok']
    assert edge['evidence']['icon_ok'] is False
    assert edge['evidence']['historical_image_evidence']['status']=='verified'


def test_pre_map_consumes_actual_cash_shop_memory_close(scene,shop):
    s=scene;s.pages=[page('cash_shop',read_shop(shop)),page('main_hud')]
    map_atlas.dismiss_pre_map_blockers(AppConfig(),s.win)
    assert s.clicks==[(s.win,1862,58)] and s.reads==['cash_shop','main_hud']


def test_pre_map_uses_actual_ingredient_cancel_before_parent_returns(scene,guide_model):
    s=scene;s.pages=[page('ingredient_guide',read_guide(guide_model)),page('item_info',controls('item_card')),
                    page('inventory',controls('inventory')),page('main_hud')]
    map_atlas.dismiss_pre_map_blockers(AppConfig(),s.win)
    assert [row[1:] for row in s.clicks]==[(960,1303),(1862,58),(1862,58)]
    assert s.reads==['ingredient_guide','item_info','inventory','main_hud']


@pytest.mark.parametrize('declared_enabled',[False,True])
def test_pre_map_respects_recorded_stella_disable_and_declared_enabled_state(scene,stella_model,declared_enabled):
    if declared_enabled:stella_model.put(stella_model.o.field(stella_model.control,'canExecuteNullable'),'<BB',1,1)
    s=scene;s.pages=[page('overlay',read_stella(stella_model)),page('main_hud')]
    map_atlas.dismiss_pre_map_blockers(AppConfig(),s.win)
    assert s.clicks==([(s.win,1862,58)] if declared_enabled else [])
    assert s.reads==(['overlay','main_hud'] if declared_enabled else ['overlay'])


def test_refused_shop_close_stops_after_one_native_click(scene,shop):
    s=scene;s.refused=True;s.pages=[page('cash_shop',read_shop(shop)),page('main_hud')]
    map_atlas.dismiss_pre_map_blockers(AppConfig(),s.win)
    assert s.clicks==[(s.win,1862,58)] and s.reads==['cash_shop']


def test_formal_shop_recognition_reaches_the_new_navigation_source(shop,monkeypatch):
    reader=install(shop,monkeypatch)
    try:
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='cash_shop' and where.known
        assert ui_act._from_node(where)=='cash_shop'
        path=ui_nav.path_edges(ui_act._from_node(where),'main_hud')
        assert path and path[0]['id']=='cash_shop_close_main_hud'
    finally:reader._h=None
