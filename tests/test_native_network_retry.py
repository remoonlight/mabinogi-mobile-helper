
from mm_assist.platform import match as _image_match
import copy
import json
import struct
import time
from pathlib import Path
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import network_ui
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.perception import network_retry
from test_network_retry import scene,run


def arena(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/network_retry_20261206.json').read_text(encoding='utf8'))
    data={}
    for row in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(h,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:value for i,value in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(network_ui,'resolve_klass',lambda *a:source['uiapi_klass'])
    o=_Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+10))
    return source,o,put


def test_actual_network_popup_and_retry_coordinates_need_no_pixels_or_ocr(monkeypatch):
    from mm_assist.life_plan import node_inspect
    from mm_assist.life_execute import ui_logic
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    source,_,_=arena(monkeypatch)
    native=network_ui.read_network_dialog(1,1,1,1920,1440,budget_s=2)
    assert native==source['fact'] and native['present']
    def forbidden(*a,**k):pytest.fail('native retry used image/OCR recognition')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    monkeypatch.setattr('cv2.matchTemplate',forbidden)
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',lambda:NS(read_network_ui=lambda *a,**k:native))
    assert network_retry.observe_network_retry(ClientGeometry((1440,1920)),NS(width=1920,height=1440))==(1130,1296)
    for symbol in ('match_template',):monkeypatch.setattr(_image_match, symbol, forbidden)
    view=NS(ui_stack_names=source['stack'],ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=native)
    assert not node_inspect.inspect_needs_grab('overlay',view)
    result=node_inspect.compute_inspect(None,view=view)
    assert result['node']=='network_retry' and result['source']=='stack+mem'
    assert result['cost']['tpl_n']==result['cost']['ocr_n']==0
    assert node_inspect.inspect_page_zh(result['node'],stack_ready=True)==network_ui.TITLE
    assert ui_logic.node_from_mem(view)[0]=='network_retry'
    stack=UiStackSnap(names=source['stack'],ready=True,sampled_ts=time.time())
    reader=NS(_h=1,read=lambda **k:stack,read_network_ui=lambda *a,**k:native)
    assert ui_logic.resolve_navigation(ClientGeometry((1440,1920)),reader=reader).node=='network_retry'


@pytest.mark.parametrize('change',['transition','title_model','dirty_button_model','root_binding','covered','data_binding'])
def test_unstable_or_unbound_network_dialog_is_unknown_not_gone(monkeypatch,change):
    source,o,put=arena(monkeypatch);stacking,popup,control,data=source['fact']['identity']
    if change=='transition':put(o.field(o.link(popup,'transition'),'state'),'<i',1)
    elif change=='title_model':put(o.field(data,'Title'),'<Q',o.link(data,'Message'))
    elif change=='root_binding':put(o.field(o.link(o.link(popup,'transition'),'ui'),'<RootObject>k__BackingField'),'<Q',control)
    elif change=='covered':
        players=o.ptr(stacking+0x18);array=o.ptr(players+0x10);first=o.ptr(array+0x20);last=o.ptr(array+0x30)
        put(array+0x20,'<Q',last);put(array+0x30,'<Q',first)
    elif change=='data_binding':
        group=o.link(data,'ButtonGroupData');values=o.link(o.link(group,'ButtonDataList'),'_items')
        put(values+0x20,'<Q',o.ptr(values+0x28))
    else:
        helper=o.link(o.link(control,'buttons'),'buttonCollectionProxyHelper');proxies=o.link(helper,'itemProxies')
        proxy=o.ptr(o.link(proxies,'_items')+0x20)
        put(o.field(o.link(proxy,'modelElement'),'isDirty'),'<B',1)
    native=network_ui.read_network_dialog(1,1,1,1920,1440,budget_s=2)
    assert native is None
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',lambda:NS(read_network_ui=lambda *a,**k:native))
    from mm_assist.life_plan.game_stop import FrameUnavailable
    with pytest.raises(FrameUnavailable):network_retry.observe_network_retry(ClientGeometry((1440,1920)),NS(width=1920,height=1440))


def test_disabled_retry_remains_present_and_cannot_authorize_input(monkeypatch):
    source,o,put=arena(monkeypatch)
    button=source['fact']['buttons']['重新嘗試']['control'];put(o.field(button,'interactable'),'<B',0)
    native=network_ui.read_network_dialog(1,1,1,1920,1440,budget_s=2)
    assert native['present'] and not native['buttons']['重新嘗試']['usable']
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',lambda:NS(read_network_ui=lambda *a,**k:native))
    from mm_assist.life_plan.game_stop import FrameUnavailable
    with pytest.raises(FrameUnavailable):network_retry.observe_network_retry(ClientGeometry((1440,1920)),NS(width=1920,height=1440))


def test_empty_current_players_can_establish_native_absence(monkeypatch):
    source,o,put=arena(monkeypatch)
    players=o.ptr(source['fact']['identity'][0]+0x18);put(players+0x1c,'<i',0)
    native=network_ui.read_network_dialog(1,1,1,1920,1440,budget_s=2)
    assert native['present'] is False and native['buttons']=={}


def test_background_publishes_only_paired_current_network_fact(monkeypatch):
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    from mm_assist.perception.scene import SceneMonitor
    from mm_assist.life_plan import node_inspect
    source,_,_=arena(monkeypatch);native=copy.deepcopy(source['fact']);identity={'pid':123,'birth':1}
    native['process_identity']=identity;stack=UiStackSnap(names=source['stack'],ready=True,sampled_ts=time.time(),process_identity=identity)
    calls=[];mon=object.__new__(SceneMonitor);mon._last_win=NS(hwnd=123,width=1920,height=1440)
    mon._stack_reader=NS(read=lambda **k:copy.deepcopy(stack),read_network_ui=lambda *a,**k:calls.append(1) or copy.deepcopy(native))
    mon._stack_reuse_started=None;mon._stack_reuse_n=0
    result=mon._stack_snap()
    assert calls==[1,1] and result.mmml_view==native
    view=NS(ui_stack_names=result.names,ui_stack_ready=result.ready,ui_stack_ts=result.sampled_ts,mmml_view=result.mmml_view)
    assert node_inspect.compute_inspect(None,view=view)['node']=='network_retry'
    native['process_identity']={'pid':124,'birth':1}
    assert mon._stack_snap().mmml_view is None


def test_unknown_native_sample_does_not_end_five_second_retry_wait(scene,monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/network_retry_20261206.json').read_text(encoding='utf8'))
    reads=[]
    def observe(*a,**k):
        reads.append(1)
        if len(reads)==2:return None
        return {**source['fact'],'present':not bool(scene.clicks)}
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',lambda:NS(read_network_ui=observe))
    monkeypatch.setattr(scene.m,'_network_retry_point',network_retry.observe_network_retry)
    monkeypatch.setattr(scene.m,'detect_game_stop',lambda frame:())
    monkeypatch.setattr('mm_assist.perception.network_toast.network_unstable',lambda frame,**kw:False)
    assert run(scene)==[]
    assert len(scene.clicks)==1 and scene.clicks[0][:3]==pytest.approx((10,433,497),abs=.001)
    assert len(reads)>=5
