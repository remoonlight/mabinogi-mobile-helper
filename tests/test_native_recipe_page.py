
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan import node_inspect
from mm_assist.memory.readers.mmml_ui import select_buttons


def current_view(kind='recipe'):
    raw=json.loads((Path(__file__).parent/f'fixtures/mmml_controls/{kind}.json').read_text(encoding='utf8'))
    if kind=='facility':
        from mm_assist.memory.readers.facility_ui import select_facility_view
        native=select_facility_view(raw['fact']['render'],0)
        native.update(identity=raw['fact']['identity'])
        names=['CraftingHubPopupUIInstance','AlteringFacilityPopupUIInstance']
    else:
        native=select_buttons(raw['fact']['render'])
        native.update(profile='recipe',facility='metal',identity=raw['fact']['identity'],
                      texts=[e['text'] for e in raw['fact']['render']['elements'] if e.get('text')])
        names=raw['stack']
    return NS(ui_stack_names=names,ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=native)


def test_captured_native_recipe_page_needs_no_facility_title_pixels(monkeypatch):
    from mm_assist.perception import process_sense
    def forbidden(*a,**k):pytest.fail('native recipe page requested image or OCR recognition')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    result=node_inspect.compute_inspect(np.zeros((1440,1920,3),np.uint8),view=current_view())
    assert result['node']=='facility:metal:合金鋼錠' and result['source']=='stack+mem'
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0


@pytest.mark.parametrize('change', ['none', 'wrong_material', 'wrong_amount', 'extra_material', 'missing_materials'])
def test_current_iron_detail_uses_canonical_title_only_with_exact_recipe_inputs(change):
    raw=json.loads((Path(__file__).parent/'fixtures/mmml_controls/iron_recipe_current_20261208.json').read_text('utf8'))
    native=raw['fact']
    if change=='wrong_material':native['materials']={'礦石':10}
    if change=='wrong_amount':native['materials']={'鐵礦石':9}
    if change=='extra_material':native['materials']['煤炭']=1
    if change=='missing_materials':native.pop('materials')
    view=NS(ui_stack_names=raw['stack'],ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=native)
    result=node_inspect.compute_inspect(None,view=view,client_size=(1920,1440))
    assert result['node']==('facility:metal:鐵錠' if change=='none' else '')
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0


@pytest.mark.parametrize('with_frame', [False, True])
def test_current_iron_detail_navigation_rechecks_same_declared_client_size(with_frame):
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    from mm_assist.life_execute.ui_logic import resolve_navigation
    raw=json.loads((Path(__file__).parent/'fixtures/mmml_controls/iron_recipe_current_20261208.json').read_text('utf8'))
    native=raw['fact']
    snap=UiStackSnap(names=raw['stack'],ready=True,sampled_ts=time.time(),process_identity=native['process_identity'])
    reader=NS(_h=1,read=lambda **kw:copy.deepcopy(snap),read_mmml_ui=lambda *a:copy.deepcopy(native),
              read_facility_ui=lambda:None)
    frame=np.zeros((1440,1920,3),np.uint8) if with_frame else None
    where=resolve_navigation(frame,reader=reader,native_only=True,client_size=(1920,1440))
    assert where.node=='facility:metal:鐵錠' and where.source=='direct+mem'


@pytest.mark.parametrize('label',['前往加工','加工'])
def test_current_iron_detail_process_button_accepts_exact_native_recipe_title(label):
    from mm_assist.perception.process_sense import locate_process_button
    raw=json.loads((Path(__file__).parent/'fixtures/mmml_controls/iron_recipe_current_20261208.json').read_text('utf8'))
    native=raw['fact'];button=native['buttons'].pop('前往加工');native['buttons'][label]=button
    result=locate_process_button(np.zeros((1440,1920,3),np.uint8),memory_view=native,facility='metal',recipe='鐵錠')
    x,y,w,h=button['rect'];sw,sh=native['screen_size']
    assert result['ok'] and result['materials_ok'] and result['recipe']=='鐵錠'
    assert result['at_facility']==(label=='加工')
    assert result['click_client']==[round((x+w/2)*1920/sw),round((y+h/2)*1440/sh)]


@pytest.mark.parametrize('change',['wrong_material','wrong_amount','extra_material','missing_materials',
                                  'wrong_title','wrong_facility','disabled'])
def test_current_iron_process_button_refuses_other_recipe_or_unavailable_button(change):
    from mm_assist.perception.process_sense import locate_process_button
    raw=json.loads((Path(__file__).parent/'fixtures/mmml_controls/iron_recipe_current_20261208.json').read_text('utf8'))
    native=raw['fact']
    if change=='wrong_material':native['materials']={'礦石':10}
    if change=='wrong_amount':native['materials']={'鐵礦石':9}
    if change=='extra_material':native['materials']['煤炭']=1
    if change=='missing_materials':native.pop('materials')
    if change=='wrong_title':native['texts']=[t.replace('鐵錠','鋼錠') for t in native['texts']]
    if change=='wrong_facility':native['facility']='wood'
    if change=='disabled':native['buttons']['前往加工']['usable']=False
    result=locate_process_button(np.zeros((1440,1920,3),np.uint8),memory_view=native,facility='metal',recipe='鐵錠')
    assert not result['ok']


@pytest.mark.parametrize('change',['stale','unready','blocked','wrong_parent','duplicate_panel',
                                   'wrong_root','invalid_identity','wrong_size','unknown_recipe','ambiguous_recipe'])
def test_native_recipe_identity_requires_current_uncovered_matching_window(change):
    view=current_view();view.mmml_view=copy.deepcopy(view.mmml_view)
    if change=='stale':view.ui_stack_ts-=5
    elif change=='unready':view.ui_stack_ready=False
    elif change=='blocked':view.ui_stack_names.append('ClickShieldUIState')
    elif change=='wrong_parent':view.ui_stack_names[1]='CraftingFacilityPopupUIInstance'
    elif change=='duplicate_panel':view.ui_stack_names.append('AlteringPanelPopupUIInstance')
    elif change=='wrong_root':view.mmml_view['view_root'][0]+=1
    elif change=='invalid_identity':view.mmml_view['identity'][0]=0
    elif change=='wrong_size':view.mmml_view['screen_size']=[100,100]
    elif change=='unknown_recipe':view.mmml_view['facility']='wood'
    else:view.mmml_view['texts'].append('鋼錠')
    assert node_inspect._native_process_node(np.zeros((1440,1920,3),np.uint8),view)==''


@pytest.mark.parametrize('kind',['facility','recipe'])
def test_watch_publishes_native_process_pages_without_ocr_or_title_images(monkeypatch,tmp_path,kind):
    from mm_assist.memory.readers.scene import MemSceneInfo
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    from mm_assist.perception import process_sense
    from mm_assist.perception.scene import SceneMonitor
    from mm_assist.perception.state_ui import build_state_ui_payload,read_state_ui
    view=current_view(kind);identity={'pid':123,'build_id':'test'}
    view.mmml_view['process_identity']=identity
    stack=UiStackSnap(names=view.ui_stack_names,ready=True,sampled_ts=time.time(),process_identity=identity)
    calls=[]
    def native(profile):
        calls.append('auto')
        return None if kind=='facility' else copy.deepcopy(view.mmml_view)
    def facility():calls.append('facility');return copy.deepcopy(view.mmml_view)
    mon=object.__new__(SceneMonitor)
    mon._last_win=NS(hwnd=123,width=1920,height=1440)
    mon._stack_reader=NS(read=lambda **k:copy.deepcopy(stack),read_mmml_ui=native,
                         read_facility_ui=facility)
    mon._stack_reuse_started=None;mon._stack_reuse_n=0;mon.last_ms=None;mon.last=None
    ms=MemSceneInfo();mon._bind_stack(ms)
    assert ms.mmml_view==view.mmml_view
    assert calls==(['auto','facility']*2 if kind=='facility' else ['auto']*2)
    payload=build_state_ui_payload(NS(),ms,pid=123)
    (tmp_path/'logs').mkdir()
    (tmp_path/'logs/state_watch_ui.json').write_text(json.dumps(payload),encoding='utf8')
    monkeypatch.setattr('mm_assist.perception.state_ui._pid_alive',lambda pid:True)
    def forbidden(*a,**k):pytest.fail('published MMML process page requested image or OCR recognition')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    result=node_inspect.compute_inspect(np.zeros((1440,1920,3),np.uint8),view=read_state_ui(root=tmp_path))
    assert result['node']==('facility:metal' if kind=='facility' else 'facility:metal:合金鋼錠')
    assert result['source']=='stack+mem' and result['cost']['tpl_n']==result['cost']['ocr_n']==0
