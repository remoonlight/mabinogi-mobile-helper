import copy
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.life_plan.live_test import dungeon_navigation_node, nav_page_matched, parse_nav_detail, scenarios


def test_dungeon_scene_uses_native_menu_button_and_stops_at_overlay(monkeypatch):
    fact=json.loads((Path(__file__).parent/'fixtures/mmml_controls/menu_current_20261209.json').read_bytes())['fact']
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**k:pytest.fail('image recognition'))
    edges=ui_nav.path_edges('system_menu','overlay')
    assert [e['id'] for e in edges]==['system_menu_dungeon_overlay']
    assert ui_nav.locate_edge(edges[0],None,memory_view=fact,native_only=True,client_size=(1920,1440))==(1453,550)
    disabled=copy.deepcopy(fact);disabled['buttons']['深淵']['usable']=False
    assert ui_nav.locate_edge(edges[0],None,memory_view=disabled,native_only=True,client_size=(1920,1440)) is None
    assert parse_nav_detail(scenarios()['nav:dungeon_list'].detail)==('overlay','','','')
    assert not nav_page_matched('overlay','dungeon_list')
    assert nav_page_matched('dungeon_list','dungeon_list')


@pytest.mark.parametrize('change',['valid','not_ready','missing_instance','missing_state','covered','entry','duplicate','wrong_page'])
def test_dungeon_arrival_requires_current_uncovered_list(change):
    where=SimpleNamespace(node='overlay',stack_ready=True,stack_names=['DungeonListUIInstance','DungeonListUIState','TutorialTooltipUIState'])
    if change=='not_ready':where.stack_ready=False
    if change=='missing_instance':where.stack_names.remove('DungeonListUIInstance')
    if change=='missing_state':where.stack_names.remove('DungeonListUIState')
    if change=='covered':where.stack_names.append('ButtonCommonPopupInstance')
    if change=='entry':where.stack_names.append('DungeonEntryUIInstance')
    if change=='duplicate':where.stack_names.append('DungeonListUIInstance')
    if change=='wrong_page':where.node='main_hud'
    assert dungeon_navigation_node(where)==('dungeon_list' if change=='valid' else '')
