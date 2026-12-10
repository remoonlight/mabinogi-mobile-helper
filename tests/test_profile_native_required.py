
from mm_assist.platform import match as _image_match
import json,time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from mm_assist.life_plan import node_inspect as ni
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.life_execute.ui_logic import resolve_navigation
from mm_assist.life_execute import ui_logic

FOLDER=Path(__file__).parent/'fixtures'
TABS=json.loads((FOLDER/'prefab_controls/profile_tabs_20261012.json').read_text('utf8'))['rows']


def forbid_pixels(monkeypatch):
    def forbidden(*a,**kw):pytest.fail('profile/skill shell requested image recognition')
    for name in ('match_template',):
        monkeypatch.setattr(_image_match, name, forbidden)


def view(row):
    return NS(ui_stack_names=row['stack_names'],ui_stack_ready=True,ui_stack_error='',ui_stack_ts=time.time(),
              profile_category=row['category'],profile_identity=(int(row['instance'],16),int(row['viewmodel'],16)))


@pytest.mark.parametrize('label',tuple(TABS))
def test_historical_four_tab_facts_classify_without_pixels(monkeypatch,label):
    forbid_pixels(monkeypatch);row=TABS[label];current=view(row)
    for image in (None,np.zeros((200,200,3),np.uint8)):
        result=ni.compute_inspect(image,view=current)
        assert result['node']==row['expected'] and result['source']=='stack+mem'
        assert result['cost']['tpl_n']==result['cost']['ocr_n']==0
    assert not ni.inspect_needs_grab('profile',current)


@pytest.mark.parametrize('fault',['state_only','missing','stale','identity','category','skill_state_only'])
def test_missing_current_shell_fact_waits_without_image_fallback_or_capture(monkeypatch,fault):
    forbid_pixels(monkeypatch);current=view(TABS['info'])
    if fault=='state_only':current.ui_stack_names=['NewProfileUIState']
    elif fault=='missing':current.profile_category=None
    elif fault=='stale':current.ui_stack_ts-=10
    elif fault=='identity':current.profile_identity=(0,0)
    elif fault=='category':current.profile_category=True
    else:current.ui_stack_names=['LivingSkillUIState','HudUIStepState']
    result=ni.compute_inspect(np.zeros((200,200,3),np.uint8),view=current)
    assert result['node']=='' and result['xy'] is None and result['source']=='pending'
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0
    assert not ni.inspect_needs_grab('life_grid' if fault=='skill_state_only' else 'profile',current)
    assert result['native_pending']
    previous={'node':'profile:info','xy':(10,20),'profile_mem':True,'stack_sampled_ts':current.ui_stack_ts-1}
    held,_=ni.hold_inspect_payload(previous,result)
    assert held['node']=='' and held['xy'] is None
    previous['stack_sampled_ts']=time.time()+1
    assert ni.hold_inspect_payload(previous,result)[0]==previous


def test_navigation_rechecks_current_profile_before_using_a_tab(monkeypatch):
    forbid_pixels(monkeypatch);row=TABS['info'];current=view(row)
    def snap(category):
        return UiStackSnap(names=current.ui_stack_names,ready=True,sampled_ts=time.time(),
                           profile_category=category,profile_identity=current.profile_identity)
    samples=iter([snap(0),snap(3)])
    result=resolve_navigation(object(),reader=NS(read=lambda **kw:next(samples)))
    assert result.source=='direct_transition' and result.node=='unknown'


def test_profile_after_read_error_never_authorizes_old_tab(monkeypatch):
    forbid_pixels(monkeypatch);current=view(TABS['info'])
    def snap(error=''):
        return UiStackSnap(names=current.ui_stack_names,ready=True,sampled_ts=time.time(),
                           profile_category=0,profile_identity=current.profile_identity,error=error)
    samples=iter([snap(),snap('stack_read_reused')])
    result=resolve_navigation(object(),reader=NS(read=lambda **kw:next(samples)))
    assert result.node=='unknown' and result.source=='direct_transition'


def test_cached_profile_label_does_not_override_missing_current_tab(monkeypatch):
    current=view(TABS['info']);current.profile_category=None
    monkeypatch.setattr(ui_logic,'read_inspect_page',lambda **kw:'profile:info')
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **kw:{'node':'profile:info','stack_names':current.ui_stack_names})
    assert ui_logic.node_from_mem(current)[0]=='unknown'
    result=ui_logic.resolve_ui_node(view=current)
    assert result.node=='unknown' and not ui_logic.ui_settled(resolve=lambda _:result)


def test_current_native_skill_overrides_cached_coarse_profile(monkeypatch):
    from test_native_skill_publication import fact
    from test_skill_native_required import view as skill_view
    current=skill_view(fact())
    monkeypatch.setattr(ui_logic,'read_inspect_page',lambda **kw:'profile:info')
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **kw:{'node':'profile:info','stack_names':current.ui_stack_names})
    assert ui_logic.node_from_mem(current)[0]=='gather_skill:mine'
    assert ui_logic.resolve_ui_node(view=current).node=='gather_skill:mine'
