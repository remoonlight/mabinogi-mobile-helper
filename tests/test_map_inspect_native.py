
from mm_assist.platform import match as _image_match
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_plan import node_inspect as ni

FRAME=NS(shape=(1440,1920,3),size=1920*1440*3)


@pytest.fixture(autouse=True)
def forbid_visual_map_refinement(monkeypatch):
    from mm_assist.life_execute import repair_dialog,ui_nav
    def forbidden(*a,**k):pytest.fail('map inspection requested image/OCR')
    for name in ('match_template',):monkeypatch.setattr(_image_match, name, forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    monkeypatch.setattr(repair_dialog,'npc_dialog_visible',lambda *a,**k:False)
    monkeypatch.setattr(ui_nav,'_hud_xy',lambda *a,**k:None)
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',forbidden)


@pytest.mark.parametrize('label,node',[('current','map_dunbarton'),('continent','map_continent'),('laert','map')])
@pytest.mark.parametrize('fault',['none','identity','stale','future','reused','missing_view'])
def test_map_inspection_uses_current_resource_and_never_reinterprets_pixels(label,node,fault):
    row=json.loads((Path(__file__).parent/'fixtures/map_memory'/f'{label}_20261013.json').read_text('utf-8'))['before']
    fact={**row['viewing'],'resource_name':row['resource_name'],'titles':{k:v['raw'] for k,v in row['titles'].items()}}
    view=NS(ui_stack_names=['MapUIInstance'],ui_stack_ready=True,ui_stack_ts=time.time(),
        map_identity=row['map_identity'],map_view=fact,map_type=2,geo='杜巴頓')
    if fault=='identity':view.map_identity=[0,1,2]
    elif fault=='stale':view.ui_stack_ts-=10
    elif fault=='future':view.ui_stack_ts+=10
    elif fault=='reused':view.ui_stack_error='stack_read_reused'
    elif fault=='missing_view':view.map_view=None
    out=ni.compute_inspect(FRAME,view=view)
    if fault=='none':
        assert out['node']==node and out['map_mem']
        assert out['map_view']['resource_name']==row['resource_name']
    else:
        assert out['node']=='map' and not out['map_view']
    assert out['cost']['tpl_n']==out['cost']['ocr_n']==0
    assert ni.inspect_needs_grab('map',view) is False


@pytest.mark.parametrize('map_type',[None,2])
def test_coarse_map_enum_and_player_location_cannot_supply_a_region(map_type):
    view=NS(ui_stack_names=['MapUIState','HudUIStepState'],ui_stack_ready=True,
        map_type=map_type,geo='杜巴頓')
    out=ni.compute_inspect(FRAME,view=view)
    assert out['node']=='map' and not out['map_mem']
    assert out['cost']['tpl_n']==out['cost']['ocr_n']==0
    assert ni.inspect_needs_grab('map',view) is False


@pytest.mark.parametrize('names',[[],['TutorialTooltipUIState']])
@pytest.mark.parametrize('empty_ok',[False,True])
def test_hud_or_unknown_snapshot_cannot_be_promoted_to_map_by_pixels(names,empty_ok):
    view=NS(ui_stack_names=names,ui_stack_ready=True,ui_stack_empty_ok=empty_ok,ui_stack_ts=time.time())
    out=ni.compute_inspect(FRAME,view=view)
    assert out['node'] in {'','main_hud'}
    assert out['cost']['tpl_n']==out['cost']['ocr_n']==0
