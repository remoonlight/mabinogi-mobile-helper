import copy
import json
from pathlib import Path

import pytest

from mm_assist.life_execute import medicine_process as process
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers.facility_ui import select_facility_view
from mm_assist.perception.process_sense import locate_process_recipe
from test_process_list_drag import run_list


def captured():
    p=Path(__file__).parent/'fixtures/mmml_controls/medicine_scroll_up_20261209.json'
    data=json.loads(p.read_text(encoding='utf-8'))
    view=select_facility_view(data['render'],data['facility_type'])
    return data,{**view,'identity':data['identity']}


def target():
    data,view=captured()
    return locate_process_recipe(ClientGeometry((1440,1920)),facility='medicine',
        name=data['expected_target'],memory_view=view)


def test_current_native_hidden_recipe_requires_upward_list_search():
    hit=target()
    assert not hit['ok'] and hit['error']=='not_found'
    scroll=hit['scroll']
    assert scroll['position'][1]==pytest.approx(-40.000030517578125)
    assert scroll['viewport']==pytest.approx([618,182,949.9990234375,1018])
    assert scroll['direction']=='up'
    points=process._recipe_scroll_points(ClientGeometry((1440,1920)),hit)
    assert points[0]==points[2] and points[1]<points[3]
    assert all(741.6<x<1881.6 and 218.4<y<1440 for x,y in (points[:2],points[2:]))


def test_feed_path_reveals_recipe_above_then_relocates_before_click(run_list):
    scroll=target()['scroll'];after=copy.deepcopy(scroll)
    after['position'][1]+=400;after['offset'][1]+=400;after['direction']='visible'
    result,win,drags,clicks,frames=run_list(scroll=scroll,after_scroll=after)
    assert len(drags)==1 and drags[0][1]<drags[0][3]
    assert clicks==[(100,100)] and len(frames)==2
    assert not result.ok


@pytest.mark.parametrize('change',['same','opposite','window','target','missing','layout_only'])
def test_unverified_native_scroll_stops_before_recipe_click(run_list,change):
    scroll=target()['scroll'];after=copy.deepcopy(scroll)
    if change=='opposite':after['position'][1]-=400
    if change=='window':after['identity'][0]+=1
    if change=='target':after['target_element']+=1
    if change=='missing':after=None
    if change=='layout_only':after['position'][1]+=400
    result,win,drags,clicks,frames=run_list(scroll=scroll,after_scroll=after)
    assert result.status=='recipe_scroll_unverified'
    assert len(drags)==1 and not clicks and len(frames)==2


def test_native_viewport_must_contain_both_registered_drag_endpoints():
    hit=target();hit['scroll']['viewport']=[0,0,100,100]
    with pytest.raises(ValueError,match='outside native viewport'):
        process._recipe_scroll_points(ClientGeometry((1440,1920)),hit)


def test_new_native_scroll_offset_changes_search_direction_and_visible_selection():
    data,view=captured()
    scroll=next(e for e in data['render']['elements'] if e.get('scroll_offset',[0,0])[1]<-400)
    scroll['scroll_offset'][1]=0
    changed={**select_facility_view(data['render'],data['facility_type']),'identity':data['identity']}
    hit=locate_process_recipe(ClientGeometry((1440,1920)),facility='medicine',
        name=data['expected_target'],memory_view=changed)
    assert hit['ok'] and hit['scroll']['direction']=='visible'
    assert hit['click_client']==[864,650]


@pytest.mark.parametrize('shape',[(1440,1920),(720,960)])
def test_recipe_below_current_native_viewport_keeps_downward_search(shape):
    data,view=captured()
    scroll=next(e for e in data['render']['elements'] if e.get('scroll_offset',[0,0])[1]<-400)
    scroll['scroll_offset'][1]=1500
    changed={**select_facility_view(data['render'],data['facility_type']),'identity':data['identity']}
    frame=ClientGeometry(shape)
    hit=locate_process_recipe(frame,facility='medicine',name=data['expected_target'],memory_view=changed)
    assert not hit['ok'] and hit['scroll']['direction']=='down'
    points=process._recipe_scroll_points(frame,hit)
    assert points[0]==points[2] and points[1]>points[3]
