import copy,json,struct,time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.repair_intro import _inherited_field
from mm_assist.memory.readers.button_hits import load_config

EDGE={'id':'obtain_method_back_item_info','from':'obtain_method','to':'item_info'}


@pytest.fixture
def obtain(monkeypatch):
    source=json.loads((Path(__file__).parent/'fixtures/mmml_controls/obtain_click_tables_20261209.json').read_text('utf8'));data={}
    assert source['before']['process_identity']==source['after']['process_identity']
    assert source['fact']==source['paired_fact'] and source['stop_before']==source['stop_after']
    assert source['input_count']==source['screenshots']==0
    for row in source['memory_fields']:
        for i,value in enumerate(bytes.fromhex(row['hex'])):
            address=row['address']+i
            assert address not in data or data[address]==value
            data[address]=value
    def read(handle,address,size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address,fmt,*values):data.update({address+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(facility_ui,'read_mem',read)
    monkeypatch.setattr(facility_ui,'resolve_klass',lambda handle,ga,rva:source['resolves'][str(rva)])
    monkeypatch.setattr(ui_nav,'_match',lambda *a,**kw:pytest.fail('image recognition'))
    o=_Objects(process.MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3))
    return NS(source=source,put=put,o=o,read=read)


def read_obtain(obtain):
    return facility_ui.read_active_facility(1,obtain.source['ga'],obtain.source['uiapi_rva'],_profile='obtain',budget_s=3)


def test_recorded_obtain_mask_closes_outside_panel_without_pixels(obtain):
    fact=read_obtain(obtain)
    assert fact=={k:v for k,v in obtain.source['fact'].items() if k not in ('game_pid','process_identity')}
    point=ui_nav.locate_edge(EDGE,ClientGeometry((1440,1920)),memory_view=fact)
    assert point==(508,778)
    assert point[0]<round(fact['buttons']['關閉']['content_bounds'][0]*1.2)


@pytest.mark.parametrize('fault',['player','background','entering','state','position','closable','raycast',
    'inactive','callback','multicast','gameobject','canvas','panel_rectangle','hidden','mask_bounds','full_screen_blocker'])
def test_changed_native_close_binding_does_not_publish_a_click(obtain,fault):
    o=obtain.o;fact=obtain.source['fact'];hit=fact['buttons']['關閉'];player,dimmer,target,graphic,rect,canvas,spot,game,action=fact['outside_close_identity']
    instance=o.link(player,'instance');control=o.link(hit['element'],'control');panel=o.link(control,'draggablePanelControl');off=load_config()['offsets']
    if fault=='player':obtain.put(o.field(player,'instance'),'<Q',0)
    elif fault=='background':obtain.put(_inherited_field(o,instance,'<BackgroundType>k__BackingField'),'<i',6)
    elif fault=='entering':obtain.put(o.field(player,'holdsEnteringGate'),'<B',1)
    elif fault=='state':obtain.put(o.field(control,'<State>k__BackingField'),'<i',1)
    elif fault=='position':obtain.put(o.field(control,'<NormalizedPanelPosition>k__BackingField'),'<f',.5)
    elif fault=='closable':obtain.put(o.field(panel,'<Closeable>k__BackingField'),'<B',0)
    elif fault=='raycast':obtain.put(graphic+off['Graphic.m_RaycastTarget'],'<B',0)
    elif fault=='inactive':obtain.put(o.ptr(graphic+off['UnityObject.m_CachedPtr'])+off['NativeBehaviour.active'],'<B',0)
    elif fault=='callback':obtain.put(_inherited_field(o,action,'m_target'),'<Q',player)
    elif fault=='multicast':obtain.put(_inherited_field(o,action,'delegates'),'<Q',player)
    elif fault=='gameobject':obtain.put(o.field(target,'gameObject'),'<Q',0)
    elif fault=='canvas':obtain.put(graphic+off['Graphic.m_Canvas'],'<Q',0)
    elif fault=='panel_rectangle':obtain.put(o.ptr(o.link(panel,'target')+off['UnityObject.m_CachedPtr'])+off['Transform.rect'],'<f',16)
    elif fault=='hidden':obtain.put(o.ptr(game+off['UnityObject.m_CachedPtr'])+off['GameObject.activeInHierarchy'],'<B',0)
    elif fault=='mask_bounds':obtain.put(o.ptr(rect+off['UnityObject.m_CachedPtr'])+off['Transform.rect'],'<f',16)
    else:
        cfg=facility_ui._config()['offsets'];offset=lambda key:int(cfg[key],0) if isinstance(cfg[key],str) else cfg[key]
        table=o.ptr(fact['identity'][4]+offset('Window.elements'));count=o.integer(table+offset('Dict.count'));values=o.ptr(table+offset('Dict.values'))
        name=lambda obj:o.raw(o.ptr(o.ptr(obj)+offset('klass.name')),128).split(b'\0',1)[0].decode('ascii')
        root,=[e for i in range(count) if name(e:=o.ptr(values+0x20+i*8))=='MMMLNonDrawingGraphicElement' and not o.ptr(e+offset('Element.parent'))]
        slot=o.link(root,'slot');raw=o.ptr(_inherited_field(o,slot,'<Raw>k__BackingField'));obtain.put(raw+off['Graphic.m_RaycastTarget'],'<B',1)
    current=read_obtain(obtain)
    if fault=='player':
        assert current is None
        return
    assert current and current['item_name']=='樹液'
    assert '關閉' not in current['buttons'] and 'outside_close_identity' not in current
    assert ui_nav.locate_edge(EDGE,ClientGeometry((1440,1920)),memory_view=current) is None


def test_close_callback_changed_at_snapshot_recheck_rejects_the_fact(obtain,monkeypatch):
    action=obtain.source['fact']['outside_close_identity'][-1];address=_inherited_field(obtain.o,action,'m_target');seen=0
    def changing(handle,start,size):
        nonlocal seen
        raw=obtain.read(handle,start,size)
        if raw is not None and start<=address<start+size:
            seen+=1
            if seen>1:
                raw=bytearray(raw);raw[address-start]^=1;return bytes(raw)
        return raw
    monkeypatch.setattr(facility_ui,'read_mem',changing)
    assert read_obtain(obtain) is None and seen>=2


@pytest.mark.parametrize('fault',['missing','short','zero','wrong_profile'])
def test_obtain_close_needs_current_native_mask_identity(obtain,fault):
    fact=copy.deepcopy(obtain.source['fact'])
    if fault=='missing':fact.pop('outside_close_identity')
    elif fault=='short':fact['outside_close_identity'].pop()
    elif fault=='zero':fact['outside_close_identity'][0]=0
    else:fact['profile']='recipe'
    assert ui_nav.locate_edge(EDGE,ClientGeometry((1440,1920)),memory_view=fact,native_only=True) is None
