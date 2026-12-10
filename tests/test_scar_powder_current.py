from native_geometry import fixture_sha256
import json

import pytest

from mm_assist.config import ROOT
from native_geometry import recorded_geometry
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.life_execute.medicine_process import execute_facility_feed
from mm_assist.perception import process_sense


FOLDER = ROOT / 'tests/fixtures/process_stance'
AFTER = FOLDER / 'scar_powder_after_20261205.png'
VARIANT = ROOT / 'knowledge/templates/process/medicine/傷痕花粉末_20261205.png'




def current_frame(phase):
    if phase == 'after':
        return recorded_geometry(AFTER)
    meta = json.loads((FOLDER / f'scar_powder_{phase}_window_20261205.json').read_text('utf-8'))
    source = ROOT / meta['source_frame']
    assert fixture_sha256(source) == meta['source_sha256']
    x, y, w, h = meta['client_box_in_source']
    return ClientGeometry((h,w))


def _synthetic_powder_view(phase):
    return {'facility':'medicine','identity':[0x10000,0x20000,0x30000,1,0x40000],
        'window':0x40000,'view_root':[0x30000,1],'screen_size':[1920,1440],'buttons':{},
        'named_buttons':{'傷痕花粉末':{'present':True,'usable':True,
            'rect':[1200,{'before':900,'middle':730,'after':350}[phase],164,232]}}}




@pytest.mark.parametrize('phase', ['before', 'middle', 'after'])
def test_real_feed_executor_locates_visible_recipe_without_downpaging(monkeypatch, phase):
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted', lambda: False)
    monkeypatch.setattr('mm_assist.life_execute.ui_act.stack_has_facility_result', lambda: False)
    frame = current_frame(phase)
    native=_synthetic_powder_view(phase)
    original_page,original_recipe=process_sense.detect_facility_page,process_sense.locate_process_recipe
    monkeypatch.setattr(process_sense,'detect_facility_page',lambda frame,**kw:
        original_page(frame,expected=kw.get('expected'),memory_view=native))
    monkeypatch.setattr(process_sense,'locate_process_recipe',lambda frame,**kw:
        original_recipe(frame,**{**kw,'memory_view':native}))
    hit=process_sense.locate_process_recipe(frame,facility='medicine',name='傷痕花粉末')
    assert hit['ok'] and hit['src']=='memory'
    x,y=hit['click_client']
    assert 1210<=x<=1340
    low,high={'before':(1000,1050),'middle':(820,875),'after':(445,490)}[phase]
    assert low<=y<=high
    clicks, progress = [], []
    result = execute_facility_feed(facility='medicine', recipe='傷痕花粉末',
        items={'傷痕花': 20}, facilities={'medicine': ()}, grab=lambda: frame,
        do_click=lambda x, y: clicks.append((x, y)) or False,
        sleep_fn=lambda _: None, read_stp=lambda: 0, on_progress=progress.append)
    assert result.status == 'click_yield'
    assert len(clicks) == 1
    assert '下翻配方' not in progress




def test_new_variant_preserves_original_and_existing_gate():
    meta = json.loads(VARIANT.with_suffix('.json').read_text('utf-8'))
    assert meta['source_frame'] == AFTER.relative_to(ROOT).as_posix()
    assert fixture_sha256(AFTER) == meta['source_sha256']
    assert fixture_sha256(VARIANT) == meta['template_sha256']
    x, y, w, h = meta['crop_client_px']
    assert recorded_geometry(VARIANT).shape == (h, w)
    assert 0 <= x < x + w <= recorded_geometry(AFTER).shape[1]
    assert 0 <= y < y + h <= recorded_geometry(AFTER).shape[0]
    row = next(r for r in process_sense.recipes_for_facility('medicine') if r['name'] == '傷痕花粉末')
    assert row['threshold'] == .97 and row['template_only'] is True
    assert '傷痕花粉末_1920.png' in row['template_variants']
    assert VARIANT.name in row['template_variants']
