import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.life_plan import live_test,node_inspect
from mm_assist.platform import match


def test_retired_matching_api_never_reads_frame_or_path():
    class Unreadable:
        def __getattribute__(self,name):raise AssertionError(name)
    assert match.match_template(Unreadable(),Unreadable(),threshold=.1) is None
    assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},Unreadable()) is None


def test_matching_record_keeps_native_repair_geometry():
    hit=match.MatchHit(1.,12,14,2,4,20,20)
    assert vars(hit)=={'score':1.,'cx':12,'cy':14,'x':2,'y':4,'w':20,'h':20,'margin':0.}


def test_retired_module_has_no_image_import_or_matching_implementation():
    tree=ast.parse(Path(match.__file__).read_bytes())
    assert [n.module for n in tree.body if isinstance(n,ast.ImportFrom)]==['__future__','dataclasses']
    assert not any(isinstance(n,ast.Import) for n in tree.body)
    assert ui_nav._EDGE_TEMPLATES=={} and 'overlay_x_main_hud' in ui_nav._NATIVE_EDGES


@pytest.mark.parametrize('fault',['valid','not_ready','wrong_page','state','instance','covered','owner','source','absent','diagnostic','error'])
def test_abyss_scene_only_accepts_its_own_native_page(fault):
    where=SimpleNamespace(node='overlay',stack_ready=True,
        stack_names=['AbyssDungeonSelectUIInstance','AbyssDungeonSelectUIState','HudUIStepState'],
        mmml_view={'profile':'overlay','owner_kind':'abyss_select','src':'mmml','present':True})
    if fault=='not_ready':where.stack_ready=False
    elif fault=='wrong_page':where.node='main_hud'
    elif fault=='state':where.stack_names.remove('AbyssDungeonSelectUIState')
    elif fault=='instance':where.stack_names.remove('AbyssDungeonSelectUIInstance')
    elif fault=='covered':where.stack_names.append('DungeonEntryUIInstance')
    elif fault=='owner':where.mmml_view['owner_kind']='daily_mission'
    elif fault=='source':where.mmml_view['src']='unity_prefab'
    elif fault=='absent':where.mmml_view['present']=False
    elif fault=='diagnostic':where.mmml_view['diagnostic_only']=True
    elif fault=='error':where.mmml_view['error']='reader_busy'
    assert live_test.abyss_navigation_node(where)==('abyss_select' if fault=='valid' else '')
    assert live_test.parse_nav_detail(live_test.scenarios()['nav:abyss_select'].detail)==('overlay','','','')
    assert not live_test.nav_page_matched('overlay','abyss_select')


@pytest.mark.parametrize('instance,state',[('DungeonListUIInstance','DungeonListUIState'),('DungeonEntryUIInstance','DungeonEntryUIState')])
def test_legacy_stack_without_owned_native_fact_stays_pending(instance,state):
    names=[instance,state,'HudUIStepState']
    view=SimpleNamespace(raw={'ui_stack_names':names,'ui_stack_ready':True},mmml_view=None)
    assert node_inspect._popup_node_from_view(view)==''
    assert node_inspect._native_shell_pending(names,'overlay',False,False)
