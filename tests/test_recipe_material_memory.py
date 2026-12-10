
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.memory.readers import facility_ui,mmml_ui
from mm_assist.perception import sap_sense


def recorded_button_rows(fact):
    rows={}
    for label,hit in fact['buttons'].items():
        row=rows.setdefault(hit['element'], {**hit,'labels':[]})
        row['labels'].append(label)
    return [{**rows[key],'labels':sorted(rows[key]['labels'])} for key in sorted(rows)]


def arena(monkeypatch,name='recipe_material_sap_20261206'):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls'/f'{name}.json').read_text(encoding='utf8'))
    data={}
    for row in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(h,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(facility_ui,'read_mem',read)
    semantic=int(facility_ui._config()['semantic_model']['typeinfo_rva'],16)
    monkeypatch.setattr(facility_ui,'resolve_klass',lambda h,ga,rva:source['semantic_klass'] if rva==semantic else source['uiapi_klass'])
    return source,data


def test_uncovered_recipe_with_missing_child_model_never_uses_parent_kind(monkeypatch):
    arena(monkeypatch,'recipe_material_sap_uncovered_20261206')
    assert facility_ui.read_active_facility(1,1,1,_profile='recipe',budget_s=2) is None


def test_registered_sap_recipe_publishes_native_identity_without_title_images(monkeypatch):
    from mm_assist.life_plan import node_inspect
    from mm_assist.perception import process_sense
    source,_=arena(monkeypatch,'recipe_material_sap_uncovered_20261206')
    view=NS(ui_stack_names=source['stack'],ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=source['fact'])
    def forbidden(*a,**k):pytest.fail('registered sap recipe used title pixels/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    result=node_inspect.compute_inspect(np.zeros((1440,1920,3),np.uint8),view=view)
    assert result['node']=='facility:wood:柔軟木材' and result['source']=='stack+mem'
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0


def test_material_model_event_and_name_binding_replaces_sap_icon(monkeypatch):
    from mm_assist.life_execute import ui_nav
    source,_=arena(monkeypatch)
    assert facility_ui.read_active_facility(1,1,1,_profile='recipe',budget_s=2) is None
    cfg=copy.deepcopy(facility_ui._config())
    cfg['profiles']['recipe']['parent_sets']=[[*parents,'DetailCardUIInstance'] for parents in cfg['profiles']['recipe']['parent_sets']]
    monkeypatch.setattr(facility_ui,'_config',lambda:cfg)
    fact=facility_ui.read_active_facility(1,1,1,_profile='recipe',budget_s=2)
    assert {key:value for key,value in fact.items() if key not in {'materials','button_rows'}}==source['fact']
    assert fact['button_rows']==recorded_button_rows(source['fact'])
    assert fact['materials']=={'高級木材+':15,'柔軟原木':30,'樹液':30}
    monkeypatch.setattr('mm_assist.platform.match.match_template',lambda *a,**k:pytest.fail('material template ran'))
    assert ui_nav.locate_edge({'id':'sap_ingredient','sap_control':'ingredient'},np.zeros((1440,1920,3),np.uint8),memory_view=fact)==(1603,1112)
    frame=np.zeros((1440,1920,3),np.uint8)
    assert sap_sense.locate(frame,'ingredient',memory_view=fact)==(1603,1112)
    fact['buttons']['材料:樹液']['usable']=False
    assert sap_sense.locate(frame,'ingredient',memory_view=fact) is None
    fact['facility']='metal'
    assert sap_sense.locate(frame,'ingredient',memory_view=fact) is None


@pytest.mark.parametrize('change',['wrong_event','duplicate_event','dirty_parent','offscreen','disabled','wrong_window'])
def test_material_buttons_require_unique_current_visible_usable_event(monkeypatch,change):
    source,_=arena(monkeypatch)
    render=source['render'];button=next(e for e in render['elements'] if e['ptr']==source['fact']['buttons']['材料:樹液']['element'])
    if change=='wrong_event':button['click_event'][0]=99
    elif change=='duplicate_event':
        other=next(e for e in render['elements'] if e['ptr']==source['fact']['buttons']['材料:柔軟原木']['element'])
        other['click_event']=button['click_event']
    elif change=='dirty_parent':next(e for e in render['elements'] if e['ptr']==button['parent'])['layout_dirty']=1
    elif change=='offscreen':button['layout'][0]=2000
    elif change=='disabled':button['interactable']=0
    else:button['window']+=1
    view=mmml_ui.select_buttons(render)
    assert view is None or not view['buttons'].get('材料:樹液',{}).get('usable',False)


def test_material_name_bytes_are_rechecked_before_fact_publication(monkeypatch):
    source,data=arena(monkeypatch)
    cfg=copy.deepcopy(facility_ui._config())
    cfg['profiles']['recipe']['parent_sets']=[[*parents,'DetailCardUIInstance'] for parents in cfg['profiles']['recipe']['parent_sets']]
    monkeypatch.setattr(facility_ui,'_config',lambda:cfg)
    item=next(row['ptr'] for row in source['values'] if row.get('value')=='樹液')
    original=facility_ui.read_mem;seen=0
    def changing(h,address,size):
        nonlocal seen
        raw=original(h,address,size)
        if address<=item+0x14<address+size and raw is not None:
            seen+=1
            if seen>1:
                raw=bytearray(raw);raw[item+0x14-address]^=1;return bytes(raw)
        return raw
    monkeypatch.setattr(facility_ui,'read_mem',changing)
    assert facility_ui.read_active_facility(1,1,1,_profile='recipe',budget_s=2) is None
