
from mm_assist.platform import match as _image_match
import copy,time
from types import SimpleNamespace as NS

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest
from test_native_network_retry import arena
from mm_assist.memory.readers import network_ui,ui_stack
from mm_assist.life_execute import ui_act,ui_logic
from mm_assist.life_plan import node_inspect
from mm_assist.perception import process_sense


@pytest.fixture(autouse=True)
def forbid_pixels(monkeypatch):
    monkeypatch.setattr('mm_assist.platform.match.match_template',
        lambda *a, **k: pytest.fail('native controls used pixels'))


def synthetic_confirmation(o,put,api,title='前往設備'):
    _,instances=network_ui._ui_instances(o,api,allow_empty=True)
    popup=instances['ButtonCommonPopupInstance'];control=o.link(popup,'control')
    data=o.link(o.link(o.link(o.link(control,'uiSlot'),'<Sources>k__BackingField'),'<DataSource>k__BackingField'),'data')
    def text(pointer,value):
        put(pointer+0x10,'<i',len(value));raw=value.encode('utf-16-le');put(pointer+0x14,'<'+str(len(raw))+'s',raw)
    for key,kind,slot_kind,value in (('Title','frame','CommonPopupFrameSlot',title),
            ('Message','content','CommonPopupContentSlot','確認前往設施')):
        text(o.link(data,key),value)
        slot=o.link(o.link(control,kind),'uiSlot');field=o.link(slot,'<'+key+'>k__BackingField')
        text(o.ptr(field+0xe0),value)
        if not value:put(o.ptr(field+0x10)+0x39,'<B',0)
        if key=='Message':text(o.link(control,'originalMessage'),value)
    buttons=o.link(o.link(data,'ButtonGroupData'),'ButtonDataList');values=o.link(buttons,'_items')
    text(o.link(o.ptr(values+0x20),'Label'),'取消');text(o.link(o.ptr(values+0x28),'Label'),'確認')


def generic(monkeypatch):
    source,o,put=arena(monkeypatch);synthetic_confirmation(o,put,source['uiapi_klass'])
    return source,network_ui.read_button_dialog(1,1,1,1920,1440,budget_s=2)


def synthetic_fact(frame,rect):
    return {'profile':'common_popup','present':True,'screen_size':list(frame.shape[1::-1]),
            'buttons':{'確認':{'present':True,'usable':True,'is_cancel':False,'index':0,'rect':list(rect)}},
            'fixture_kind':'synthetic_consumer_data_not_live_capture'}


def test_recorded_button_popup_has_a_generic_native_reader(monkeypatch):
    source,_,_=arena(monkeypatch)
    assert network_ui.read_button_dialog(1,1,1,1920,1440,budget_s=2)==source['fact']


def test_synthetic_confirmation_reuses_typed_models_and_geometry(monkeypatch):
    source,native=generic(monkeypatch)
    assert native['profile']=='common_popup' and native['present'] and native['title']=='前往設備'
    assert native['buttons']['確認']['is_cancel'] is False
    assert native['buttons']['取消']['is_cancel'] is True
    assert process_sense.locate_common_popup_confirm(None,memory_view=native)['error']=='empty_frame'
    frame=ClientGeometry((1440,1920))
    hit=process_sense.locate_common_popup_confirm(frame,memory_view=native)
    assert hit['ok'] and hit['src']=='memory' and hit['click_client']==[1130,1296]
    assert network_ui.read_network_dialog(1,1,1,1920,1440,budget_s=2)['present'] is False


@pytest.mark.parametrize('fault',['missing','cancel','disabled'])
def test_confirm_locator_does_not_use_ocr_for_missing_or_unusable_native_button(monkeypatch,fault):
    _,native=generic(monkeypatch)
    if fault=='missing':native={}
    elif fault=='cancel':native['buttons']['確認']['is_cancel']=True
    else:native['buttons']['確認']['usable']=False
    assert not process_sense.locate_common_popup_confirm(ClientGeometry((1440,1920)),memory_view=native)['ok']


def test_common_popup_recognition_and_missing_fact_never_use_pixels(monkeypatch):
    source,native=generic(monkeypatch)
    def forbidden(*a,**kw):pytest.fail('common popup used image/OCR')
    for name in ('match_template',):monkeypatch.setattr(_image_match, name, forbidden)
    view=NS(ui_stack_names=source['stack'],ui_stack_ready=True,ui_stack_ts=time.time(),mmml_view=native)
    record=node_inspect.compute_inspect(None,view=view)
    assert record['node']=='overlay' and record['popup_mem'] and not record['network_mem']
    assert record['cost']['tpl_n']==record['cost']['ocr_n']==0
    assert not node_inspect.inspect_needs_grab('overlay',view)
    assert ui_logic.node_from_mem(view)[0]=='overlay'
    view.mmml_view=None
    record=node_inspect.compute_inspect(None,view=view)
    assert record['node']=='' and record['native_pending'] and record['cost']['tpl_n']==record['cost']['ocr_n']==0
    assert ui_logic.node_from_mem(view)[0]=='unknown'


def test_confirm_executor_uses_current_native_button_and_independent_closure(monkeypatch):
    _,native=generic(monkeypatch);clicks=[]
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests
    reset_stage_gates_for_tests()
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',lambda:NS(read_popup_ui=lambda *a,**kw:native))
    monkeypatch.setattr(ui_act,'stack_has_common_popup',lambda **kw:True)
    monkeypatch.setattr(ui_act,'pump_aborted',lambda:False)
    monkeypatch.setattr(ui_logic,'wait_ui_params_refresh',lambda **kw:True)
    monkeypatch.setattr(ui_act,'read_state_ui',lambda **kw:NS(fresh=True,pid_alive=True,raw={
        'ui_stack_names':['AlteringFacilityPopupUIInstance'],'ui_stack_ready':True,'ui_stack_ts':time.time()+.001}))
    try:
        result=ui_act.confirm_go_facility_popup(lambda *xy:clicks.append(xy) or True,
            lambda:ClientGeometry((1440,1920)))
        assert result is None and clicks==[(1130,1296)]
    finally:reset_stage_gates_for_tests()


def test_direct_reader_pairs_generic_popup_twice_and_rejects_late_change(monkeypatch):
    source,native=generic(monkeypatch);stack=ui_stack.UiStackSnap(ready=True,names=source['stack'],sampled_ts=time.time())
    calls=[]
    def read(*a,**kw):calls.append(1);return copy.deepcopy(native)
    reader=NS(_h=1,read=lambda **kw:stack,read_popup_ui=read)
    frame=ClientGeometry((1440,1920))
    assert ui_logic.resolve_navigation(frame,reader=reader).node=='overlay' and calls==[1,1]
    def late(*a,**kw):
        result=copy.deepcopy(native);result['buttons']['確認']['usable']=len(calls)%2==0;calls.append(1);return result
    reader.read_popup_ui=late
    assert ui_logic.resolve_navigation(frame,reader=reader).node=='unknown'


def test_single_button_confirmation_preserves_model_control_binding(monkeypatch):
    source,o,put=arena(monkeypatch);synthetic_confirmation(o,put,source['uiapi_klass'])
    control=source['fact']['identity'][2];data=source['fact']['identity'][3]
    helper=o.link(o.link(control,'buttons'),'buttonCollectionProxyHelper');proxies=o.link(helper,'itemProxies')
    model=o.link(o.ptr(o.link(proxies,'_items')+0x20),'modelElement');item=o.link(model,'<CurrentData>k__BackingField')
    label=o.link(item,'Label');put(label+0x10,'<i',2);put(label+0x14,'<4s','確認'.encode('utf-16-le'))
    put(o.field(item,'IsCancel'),'<B',0);put(o.field(proxies,'_size'),'<i',1)
    put(o.field(o.link(o.link(data,'ButtonGroupData'),'ButtonDataList'),'_size'),'<i',1)
    delegate=o.link(helper,'addBack');klass=o.ptr(delegate)
    while 'm_target' not in o.fields(klass):klass=o.ptr(klass+0x58)
    collection=o.link(o.ptr(delegate+o.fields(klass)['m_target']),'collectionControl')
    entry=o.dictionary(o.link(o.link(collection,'alignmentModule'),'collectionEntries'))[0][1]
    table=o.link(o.link(entry,'modelToControlTable'),'table');assert o.dictionary(table)[0][0]==model
    put(o.field(table,'_count'),'<i',1)
    native=network_ui.read_button_dialog(1,1,1,1920,1440,budget_s=2)
    assert native['present'] and list(native['buttons'])==['確認'] and native['buttons']['確認']['index']==0


def test_generic_duplicate_button_index_cannot_publish_a_confirmation(monkeypatch):
    source,o,put=arena(monkeypatch);synthetic_confirmation(o,put,source['uiapi_klass'])
    data=source['fact']['identity'][3];items=o.link(o.link(o.link(data,'ButtonGroupData'),'ButtonDataList'),'_items')
    put(o.field(o.ptr(items+0x28),'Index'),'<i',0)
    assert network_ui.read_button_dialog(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('null',[False,True])
def test_titleless_confirmation_keeps_current_body_and_buttons(monkeypatch,null):
    source,o,put=arena(monkeypatch);synthetic_confirmation(o,put,source['uiapi_klass'],title='')
    if null:
        control=source['fact']['identity'][2];data=source['fact']['identity'][3]
        text=o.link(o.link(o.link(control,'frame'),'uiSlot'),'<Title>k__BackingField')
        put(text+0xe0,'<Q',0);put(o.field(data,'Title'),'<Q',0)
    native=network_ui.read_button_dialog(1,1,1,1920,1440,budget_s=2)
    assert native['present'] and native['title']=='' and native['message']=='確認前往設施'
    assert process_sense.locate_common_popup_confirm(ClientGeometry((1440,1920)),memory_view=native)['ok']


def test_hidden_nonempty_native_title_is_unready(monkeypatch):
    source,o,put=arena(monkeypatch);synthetic_confirmation(o,put,source['uiapi_klass'])
    control=source['fact']['identity'][2];text=o.link(o.link(o.link(control,'frame'),'uiSlot'),'<Title>k__BackingField')
    put(o.ptr(text+0x10)+0x39,'<B',0)
    assert network_ui.read_button_dialog(1,1,1,1920,1440,budget_s=2) is None


def test_background_pairs_current_generic_popup_without_network_alias(monkeypatch):
    from mm_assist.perception.scene import SceneMonitor
    source,native=generic(monkeypatch);identity={'pid':123,'birth':1};native['process_identity']=identity
    stack=ui_stack.UiStackSnap(ready=True,names=source['stack'],sampled_ts=time.time(),process_identity=identity)
    calls=[];reader=NS(read=lambda **kw:copy.deepcopy(stack),read_popup_ui=lambda *a,**kw:calls.append(1) or copy.deepcopy(native))
    monitor=object.__new__(SceneMonitor);monitor._stack_reader=reader;monitor._last_win=NS(hwnd=1,width=1920,height=1440)
    monitor._stack_reuse_started=None;monitor._stack_reuse_n=0
    assert monitor._stack_snap().mmml_view==native and calls==[1,1]
    native['process_identity']={'pid':124,'birth':1}
    assert monitor._stack_snap().mmml_view is None


@pytest.mark.parametrize('changed',[False,True])
def test_popup_reader_route_keeps_shared_identity_checks(monkeypatch,changed):
    source,native=generic(monkeypatch);reader=ui_stack.Il2CppUiStackReader();reader._h=1;reader._pid=123;reader._ga=1
    reader._rva['UIAPI']=1;identity={'pid':123,'birth':1,'build_id':'tw-20261202-unity-b1ef9f51'};calls=[]
    def current(*a):
        calls.append(1)
        return {**identity,'birth':2} if changed and len(calls)>1 else identity
    monkeypatch.setattr(ui_stack,'read_identity',current);monkeypatch.setattr(ui_stack,'find_game_pid',lambda:123)
    try:
        result=reader.read_popup_ui(1920,1440)
        assert result is None if changed else result=={**native,'game_pid':123,'process_identity':identity}
    finally:reader._h=None;reader.close()
