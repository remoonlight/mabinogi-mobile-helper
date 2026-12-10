"""Retained first viewport drives one proven list gesture, never a blind retry."""
from types import SimpleNamespace
import numpy as np
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import insect_obtain as flow, ui_act
from mm_assist.perception import insect_obtain_sense as sense
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests




@pytest.fixture
def scenario(monkeypatch):
    flow.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests()
    first=np.zeros((1440,1920,3),np.uint8)
    ticks, state = [1000.0], {'view': 0}
    images = [first, first.copy()]
    drags, clicks = [], []
    def native_view():
        n=state['view'];positions={};buttons={}
        for label,x,y in (('高級繃帶',1047,1258-489*n),('卓越繃帶',840,1840-489*n)):
            if state.get('no_anchor'):continue
            rect=[x-50,y-25,100,50];positions[label]=rect
            if 0<=rect[1] and rect[1]+rect[3]<=1440:
                buttons[label]={'present':True,'usable':True,'rect':rect}
        if n>=state.get('target_at',1):
            dx=20*state.get('target_reads',0) if state.get('moving') else 0
            state['target_reads']=state.get('target_reads',0)+1
            buttons['連擊強化秘藥']={'present':True,'usable':True,'rect':[1300+dx,900,180,30]}
        return {'profile':'craft','texts':['道具'],'screen_size':[1920,1440],'positions':positions,'buttons':buttons}
    monkeypatch.setattr(sense,'phase',lambda *a,**kw:pytest.fail('native list used pixels'))
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: state.get('cancel', False))
    def resolve(image):
        return SimpleNamespace(node=state.get('node', 'craft_items'),mmml_view=native_view(),
            stack_ready=not state.get('unready', False),
            stack_sampled_ts=999 if state.get('stale') else ticks[0]+.001)
    def drag(x0,y0,x1,y1,**kw):
        drags.append((x0,y0,x1,y1,kw))
        state['view'] = 1
        return True
    def sleep(seconds):
        ticks[0] += seconds
    args = dict(grab=lambda: images[state['view']], do_drag=drag,
        do_click=lambda *xy: clicks.append(xy) or False, resolve=resolve,
        sleep_fn=sleep, now_fn=lambda: ticks[0])
    yield args, state, drags, clicks
    flow.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests()


def test_missing_potion_first_pages_down_then_relocates_on_fresh_view(scenario):
    args,state,drags,clicks=scenario
    result=flow.execute_insect_obtain(mat='滴答螢火蟲', **args)
    assert len(drags)==1 and clicks==[(1390,915)]
    x0,y0,x1,y1,kw=drags[0]
    assert x0==x1 and y0>y1 and kw['end_hold_s']==.4
    assert not result.ok and not result.action_issued


@pytest.mark.parametrize('problem',['wrong_page','stale','pause','unchanged','exception','refused'])
def test_bad_after_view_never_clicks_or_repeats_scroll(scenario, problem):
    args,state,drags,clicks=scenario
    def drag(*xy,**kw):
        drags.append(xy)
        if problem=='wrong_page':state['node']='craft_hub'
        if problem=='stale':state['stale']=True
        if problem=='pause':state['cancel']=True
        if problem=='exception':raise RuntimeError('after mouse down')
        return problem!='refused'
    args['do_drag']=drag
    result=flow.execute_insect_obtain(mat='滴答螢火蟲', **args)
    assert not result.ok and not result.action_issued and len(drags)==1 and not clicks
    if problem not in {'refused','pause'}:
        reset_stage_gates_for_tests()
        state.pop('stale',None);state.pop('node',None)
        flow.execute_insect_obtain(mat='滴答螢火蟲', **args)
        assert len(drags)==1 and not clicks


def test_entry_only_page_calibration_cannot_scroll_or_choose_recipe(scenario):
    args,state,drags,clicks=scenario
    result=flow.execute_insect_obtain(mat='滴答螢火蟲', entry_only=True, **args)
    assert result.ok and result.status=='page_matched' and not drags and not clicks


def test_no_scroll_anchor_never_blind_drags(scenario, monkeypatch):
    args,state,drags,clicks=scenario
    state['no_anchor']=True
    result=flow.execute_insect_obtain(mat='滴答螢火蟲', **args)
    assert not result.ok and not drags and not clicks


def test_target_moving_after_paging_is_not_clicked(scenario, monkeypatch):
    args,state,drags,clicks=scenario
    state['moving']=True
    result=flow.execute_insect_obtain(mat='滴答螢火蟲',**args)
    assert result.status=='insect_items_moving' and len(drags)==1 and not clicks


@pytest.mark.parametrize('change',[{'x':True},{'end_y':.9},{'max_drags':4},{'list_roi':[.1,.1,2,.8]}])
def test_invalid_drag_configuration_cannot_supply_coordinates(monkeypatch,tmp_path,change):
    import json
    original=ROOT/'knowledge/ui/config/process_navigation.json'
    data=json.loads(original.read_text('utf-8'))
    data['insect_items_list_down'].update(change)
    config=tmp_path/'knowledge/ui/config/process_navigation.json'
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps(data),'utf-8')
    image=np.zeros((1440,1920,3),np.uint8)
    native={'profile':'craft','texts':['道具'],'screen_size':[1920,1440],
            'buttons':{'高級繃帶':{'present':True,'usable':True,'rect':[1000,600,80,40]}}}
    with pytest.raises(ValueError):sense.items_down_points(image,root=tmp_path,memory_view=native)


def test_three_viewports_each_require_new_landmark_progress_before_next_drag(scenario,monkeypatch):
    args,state,drags,clicks=scenario
    state['target_at']=3
    first=args['grab']()
    args['grab']=lambda:first.copy()
    def drag(*xy,**kw):
        assert '滴答螢火蟲' not in flow._items_scroll_after
        state['view']+=1;drags.append(xy);return True
    args['do_drag']=drag
    result=flow.execute_insect_obtain(mat='滴答螢火蟲',**args)
    assert len(drags)==3 and clicks==[(1390,915)] and not result.action_issued
