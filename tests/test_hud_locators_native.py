import copy
import json
import time
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import ui_logic
from mm_assist.memory.readers import ui_stack
from mm_assist.perception import hud_entry_locator as locator
from mm_assist.platform.match import MatchHit
from test_hud_navigation import fact


@pytest.fixture
def hud(monkeypatch):
    source,native=fact(monkeypatch);native['process_identity']=source['identity']
    state=NS(data=native,fault='',reads=0,images=[],source=source)
    def stack(**kwargs):
        return ui_stack.UiStackSnap(names=['TutorialTooltipUIState']+(['UnknownPopup'] if state.fault=='covered' else []),
            ready=True,sampled_ts=time.time()-(10 if state.fault=='stale' else 0),process_identity=source['identity'])
    def read(*args):
        state.reads+=1
        if state.fault=='missing':return None
        result=copy.deepcopy(state.data)
        if state.fault=='process':result['process_identity']={**source['identity'],'birth':0}
        if state.fault=='changed' and state.reads%2==0:result['buttons']['選單']['rect'][0]+=20
        if state.fault=='identity':result['identity'][0]=0
        return result
    reader=NS(_h=1,read=stack,read_hud_ui=read)
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:reader)
    def image_hit(*args,**kwargs):
        state.images.append(1);return MatchHit(x=1570,y=1293,w=100,h=100,cx=1620,cy=1343,score=1.,margin=1.)
    monkeypatch.setattr('mm_assist.platform.match.match_template',image_hit)
    return state


def entry(kind):
    data=json.loads((ROOT/'knowledge/ui/contracts/main_hud_entry_capture.json').read_text('utf8'))
    return next(row for row in data['entries'] if row['id']==kind)


def observation(frame):return ui_logic.resolve_navigation(frame,native_only=True)


@pytest.mark.parametrize('kind,expected',[('menu',(1618,58)),('bag',(1621,1343))])
def test_menu_and_bag_use_native_geometry_and_screen_origin(hud,kind,expected):
    frame=ClientGeometry((1440,1920))
    result=locator.locate_hud_entry(entry(kind),frame,screen_origin=(300,200),native_where=observation(frame))
    assert result['feature_ok'] and result['position_ok'] and result['accepted']
    assert result['click']['client']==list(expected)
    assert result['click']['screen']==[expected[0]+300,expected[1]+200]
    assert result['click']['norm']==pytest.approx([expected[0]/1920,expected[1]/1440])
    assert hud.reads==2 and not hud.images


@pytest.mark.parametrize('kind',['menu','bag'])
@pytest.mark.parametrize('fault',['missing','disabled','covered','stale','process','changed','identity'])
def test_invalid_native_never_uses_a_strong_image_match(hud,kind,fault):
    hud.fault=fault
    if fault=='disabled':hud.data['buttons']['選單' if kind=='menu' else '背包']['usable']=False
    frame=ClientGeometry((1440,1920))
    result=locator.locate_hud_entry(entry(kind),frame,native_where=observation(frame))
    assert not result['feature_ok'] and not result['accepted'] and result['click'] is None
    assert not hud.images


@pytest.mark.parametrize('kind',['menu','bag'])
def test_roi_center_is_not_a_substitute_for_missing_native_control(hud,kind):
    hud.fault='missing'
    frame=ClientGeometry((1440,1920))
    result=locator.locate_hud_entry(entry(kind),frame,prefer_roi_center=True,native_where=observation(frame))
    assert result['click'] is None and not result['provisional'] and not result['accepted']


@pytest.mark.parametrize('missing',[False,True])
def test_hud_confirmation_uses_formal_native_page_without_image_fallback(hud,missing):
    if missing:hud.fault='missing'
    assert ui_logic._main_hud_confirmed(ClientGeometry((1440,1920)),root=None) is (not missing)
    assert not hud.images


@pytest.mark.parametrize('kind',['menu','bag'])
def test_offline_image_never_silently_reads_live_game_memory(hud,kind):
    result=locator.locate_hud_entry(entry(kind),ClientGeometry((1440,1920)))
    assert result['click'] is None and not result['accepted']
    assert not hud.reads and not hud.images
