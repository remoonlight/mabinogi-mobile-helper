import base64
import copy
import json
import time
import zlib
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import skill_list, ui_logic
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory.readers import living_skill_ui
from mm_assist.memory.readers.ui_stack import UiStackSnap
from mm_assist.perception import item_sense


@pytest.fixture
def current():
    return json.loads((Path(__file__).parent/'fixtures/living_skill/fishing_current_20261211.json').read_text(encoding='utf-8'))


def test_current_memory_reader_publishes_paired_fishing_list_without_changing_timestamp(monkeypatch, current):
    pages={int(a):zlib.decompress(base64.b64decode(raw)) for a,raw in current['memory_pages_zlib_base64'].items()}
    def read(handle, address, size):
        result=bytearray()
        while size:
            base=address-address%4096
            if base not in pages:return None
            n=min(size,4096-address%4096)
            result.extend(pages[base][address%4096:address%4096+n]);size-=n;address+=n
        return bytes(result)
    monkeypatch.setattr('mm_assist.memory.process.read_mem',read)
    monkeypatch.setattr(living_skill_ui,'resolve_klass',lambda *a:current['uiapi_klass'])
    clock=[100.]
    monkeypatch.setattr(time,'time',lambda:clock[0])
    process=current['stack']['process_identity']
    calls=[]
    def native(width,height):
        clock[0]+=.01
        value=living_skill_ui.read_living_skill(1,2,3,width,height)
        assert value is not None
        calls.append(value)
        return {**value,'process_identity':process}
    def stack(**kwargs):
        return UiStackSnap(ready=True,names=current['stack']['names'],sampled_ts=clock[0],process_identity=process)
    reader=NS(_h=1,read=stack,read_skill_ui=native)
    where=ui_logic.resolve_navigation(ClientGeometry((1440,1920)),reader=reader,native_only=True)
    assert where.node=='gather_skill:fish' and where.source=='direct+mem'
    assert len(calls)==2 and calls[0]==calls[1] and 'sampled_ts' not in calls[0]
    assert len(where.mmml_view['catalog'])==8


def test_registered_river_fishery_geometry_uses_current_viewport(current):
    view=current['fact']
    row=next(row for row in view['catalog'] if row['name']=='河口釣魚場')
    assert row['name']=='河口釣魚場' and row['level']==25
    assert not next(r for r in view['catalog'] if r['level']==30)['unlocked']
    frame=ClientGeometry((1440,1920))
    found=item_sense.locate_skill_item(frame,skill_id='fish',name=row['name'],memory_view=view)
    assert not found['ok'] and found['scroll_plan']['direction']=='down'
    assert found['scroll_plan'].get('error') is None
    positions=item_sense.item_list_row_positions(frame,'fish',memory_view=view)
    assert positions and set(positions)<=set(view['models'])
    start,end=item_sense.item_list_scroll_drag_points(frame,memory_view=view)
    x,y,w,h=view['viewport']
    assert x<start[0]==end[0]<x+w and y<end[1]<start[1]<y+h
    scaled=item_sense.item_list_scroll_drag_points(ClientGeometry((720,960)),memory_view=view)
    assert max(abs(a/2-b) for a,b in zip((*start,*end),(*scaled[0],*scaled[1])))<=1
    invalid={**view,'viewport':None}
    with pytest.raises(ValueError):item_sense.item_list_scroll_drag_points(frame,memory_view=invalid)
    alias={'profile':'skill','skill_id':'woodcut','models':['普通樹','粗壯樹']}
    assert item_sense.scroll_plan_for_item('woodcut','粗壮樹',['普通樹'],memory_view=alias)['direction']=='down'


def test_seek_current_river_fishery_scrolls_only_current_viewport_and_then_locates_target(monkeypatch,current):
    initial=copy.deepcopy(current['fact']);after=copy.deepcopy(initial)
    rows=[v for k,v in initial['buttons'].items() if k!='關閉']
    after['buttons']={name:copy.deepcopy(hit) for name,hit in zip(initial['models'][-4:-1],rows)}
    clock=[100.];stage=[0];drags=[]
    monkeypatch.setattr(time,'time',lambda:clock[0])
    monkeypatch.setattr(skill_list,'operation_monotonic',lambda:clock[0])
    def grab():
        clock[0]+=.01
        return ClientGeometry((1440,1920))
    def sleep(dt):clock[0]+=dt
    def drag(*points):
        drags.append(points);stage[0]=1;return True
    frame=grab()
    _,hit,error=skill_list.seek_item(frame,None,skill_id='fish',name='河口釣魚場',grab=grab,
        drag=drag,validate=lambda *a:NS(mmml_view=copy.deepcopy(after if stage[0] else initial)),
        captured_at=clock[0],sleep=sleep)
    assert error is None and hit['ok'] and hit['name']=='河口釣魚場'
    assert len(drags)==1 and not skill_list._pending
    start,end=item_sense.item_list_scroll_drag_points(frame,memory_view=initial)
    assert drags==[(*start,*end)]
