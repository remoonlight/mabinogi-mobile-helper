import copy,json,struct,time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.config import load_config
from mm_assist.life_execute import ui_logic,ui_nav
from mm_assist.life_plan import node_inspect
from mm_assist.memory import process
from mm_assist.memory.readers import facility_ui,overlay_ui,ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.perception.scene import SceneMonitor
from mm_assist.platform.window import WindowInfo
from test_cash_shop_native import install
from test_inventory_ui_memory import SyntheticInventoryMemory


@pytest.fixture
def factory(monkeypatch):
    folder=Path(__file__).parent/'fixtures'
    base=json.loads((folder/'mmml_controls/daily_mission_20261210.json').read_bytes())
    geometry=json.loads((folder/'prefab_controls/inventory_tabs_current_20261208.json').read_bytes())
    def build(kind):
        source=copy.deepcopy(base);arena=SyntheticInventoryMemory();data={};refs={}
        for row in base['checked_fields']+geometry['memory_fields']:
            for i,v in enumerate(bytes.fromhex(row['hex'])):
                a=row['address']+i;assert a not in data or data[a]==v;data[a]=v
        def read(h,a,n):
            if 0x10000<=a and a+n<=len(arena.data):return arena.read(h,a,n)
            try:return bytes(data[a+i] for i in range(n))
            except KeyError:return None
        def put(a,fmt,*values):
            if a<len(arena.data):arena.put(a,fmt,*values)
            else:data.update({a+i:v for i,v in enumerate(struct.pack(fmt,*values))})
        o=_Objects(process.MemorySnapshot(1,deadline=float('inf'),reader=read))
        def obj(name,**fields):
            address,layout=arena.obj(name,fields);refs[name]=(address,layout);return address
        entry=kind=='entry';prefix='DungeonEntry' if entry else 'DungeonList'
        state=source['fact']['identity'][2];player=source['fact']['identity'][-1]
        state_object=obj(prefix+'UIState');put(state,'<Q',o.ptr(state_object))
        api=source['uiapi_class'];static=o.ptr(api+0xb8);stacking=o.ptr(static+0x50)
        system=o.ptr(static+o.fields(api)['<System>k__BackingField'])
        scope=o.link(source['fact']['identity'][3],'resourceScope')
        root_node=obj('VirtualUIObjectNode',**{'<IsDisposed>k__BackingField':0,'<Parent>k__BackingField':0})
        button_node=obj('VirtualUIObjectNode',**{'<IsDisposed>k__BackingField':0,'<Parent>k__BackingField':root_node})
        raw=geometry['tabs'][2]['raw']
        wrapper=obj('UISlot`1',virtualObject=button_node,**{'<UISystem>k__BackingField':system,'<Raw>k__BackingField':raw})
        slot=obj('GoddessDungeonEntryUISlot' if entry else 'DungeonListUISlot',virtualObject=root_node,
            **{'<UISystem>k__BackingField':system,'<CloseButton>k__BackingField':wrapper})
        ui=obj('GoddessDungeonEntryUI' if entry else 'DungeonListUI',uiSlot=slot)
        component=obj(prefix+'UIComponent',ui=ui,resourceScope=scope)
        instance=obj(prefix+'UIInstance',ui=ui,resourceScope=scope,player=player,rootUIObject=slot,
            **{'dungeonEntryUIComponent' if entry else 'dungeonListUIComponent':component,'<UIState>k__BackingField':state})
        put(player+0x28,'<Q',instance)
        source['before']['names']=[s.replace('NewDailyMission',prefix) for s in base['before']['names']]
        monkeypatch.setattr(process,'read_mem',read)
        for module in [overlay_ui,ui_stack]:
            monkeypatch.setattr(module,'resolve_klass',lambda h,ga,rva:
                source['uiapi_class'] if rva==source['rvas']['UIAPI'] else source['presentation_class'])
        model=SimpleNamespace(source=source,o=o,read=read,put=put,refs=refs,raw=raw,instance=instance,
            player=player,scope=scope,root_node=root_node,button_node=button_node,wrapper=wrapper,
            slot=slot,ui=ui,component=component,geometry=geometry,kind=kind)
        def parent(above=False):
            extra=obj('DungeonListUIInstance');parent_player=obj('UIStackingPlayer')
            put(parent_player+0x28,'<Q',extra);players=o.ptr(stacking+0x18)
            put(players+0x10,'<Q',arena.array([player,parent_player] if above else [parent_player,player]));put(players+0x1c,'<i',2)
            source['before']['names'].insert(-1,'DungeonListUIInstance')
        model.parent=parent;return model
    return build


@pytest.fixture(params=['list','entry'])
def dungeon(factory,request):return factory(request.param)


def observe(m):
    return overlay_ui.read_overlay(1,m.source['ga'],m.source['rvas']['UIAPI'],1920,1440,
        presentation_rva=m.source['rvas']['PresentationSingleton'],budget_s=3)


def test_declared_prefab_close_uses_captured_transform_without_template(dungeon,monkeypatch):
    fact=observe(dungeon)
    assert fact['owner_kind']=='dungeon_'+dungeon.kind and fact['src']=='unity_prefab'
    assert fact['buttons']['關閉']['rect']==pytest.approx([1372.8,1281.6,134.4,120])
    assert ui_nav.locate_edge({'id':'overlay_x_main_hud'},None,memory_view=fact,client_size=(1920,1440))==(1440,1342)


@pytest.mark.parametrize('dungeon,fault', [(kind,fault) for kind in ('list','entry') for fault in ('state','player','component','root','resource','system','disposed','foreign_node','cycle') if kind=='list' or fault=='component'], indirect=['dungeon'])
def test_declared_prefab_close_requires_current_root_and_owner(dungeon,fault):
    m=dungeon;o=m.o
    if fault=='state':m.put(o.field(m.instance,'<UIState>k__BackingField'),'<Q',m.instance)
    elif fault=='player':m.put(m.player+0x28,'<Q',m.component)
    elif fault=='component':m.put(o.field(m.component,'ui'),'<Q',m.component)
    elif fault=='root':m.put(o.field(m.instance,'rootUIObject'),'<Q',m.wrapper)
    elif fault=='resource':m.put(m.scope+int(facility_ui._config()['offsets']['Scope.destroyed'],0),'<B',1)
    elif fault=='system':m.put(o.field(m.wrapper,'<UISystem>k__BackingField'),'<Q',m.component)
    elif fault=='disposed':m.put(o.field(m.root_node,'<IsDisposed>k__BackingField'),'<B',1)
    elif fault=='foreign_node':m.put(o.field(m.button_node,'<Parent>k__BackingField'),'<Q',0)
    else:m.put(o.field(m.button_node,'<Parent>k__BackingField'),'<Q',m.button_node)
    assert observe(m) is None


@pytest.mark.parametrize('fault',['inactive','disabled','dirty','wrong_graphic'])
def test_declared_prefab_close_keeps_native_geometry_and_availability(dungeon,fault):
    m=dungeon;o=m.o
    from mm_assist.memory.readers.button_hits import load_config
    off=load_config()['offsets'];graphic=o.link(m.raw,'RaycastTarget');native=o.ptr(graphic+0x10)
    if fault=='inactive':m.put(native+off['NativeBehaviour.active'],'<B',0)
    elif fault=='disabled':m.put(o.field(m.raw,'currentState'),'<i',4)
    elif fault=='dirty':m.put(o.ptr(o.ptr(graphic+off['Graphic.m_RectTransform'])+0x10)+off['Transform.rect_dirty'],'<B',1)
    else:m.put(o.field(m.raw,'RaycastTarget'),'<Q',0)
    fact=observe(m)
    assert not fact or not fact['buttons']['關閉']['usable']


def test_declared_prefab_close_reaches_navigation_and_status(dungeon,monkeypatch):
    reader=install(dungeon,monkeypatch)
    try:
        where=ui_logic.resolve_navigation(None,reader=reader,native_only=True,client_size=(1920,1440))
        assert where.node=='overlay' and where.mmml_view['owner_kind']=='dungeon_'+dungeon.kind
        assert node_inspect.locate_spot('overlay','关闭/X',None,memory_view=where.mmml_view,client_size=(1920,1440))==(1440,1342)
        monitor=SceneMonitor(load_config());monitor._stack_reader=reader;monitor._last_win=WindowInfo(0,'declared',0,0,1920,1440)
        assert monitor._stack_snap().mmml_view==where.mmml_view
    finally:reader._h=None


def test_declared_prefab_snapshot_change_cannot_publish_close(dungeon,monkeypatch):
    target=dungeon.o.field(dungeon.instance,'ui');seen=[0]
    def changing(h,address,size):
        raw=dungeon.read(h,address,size)
        if raw is not None and address<=target<address+size:
            seen[0]+=1
            if seen[0]>1:
                raw=bytearray(raw);raw[target-address]^=8;return bytes(raw)
        return raw
    monkeypatch.setattr(process,'read_mem',changing)
    assert observe(dungeon) is None
    assert seen[0]>1


@pytest.mark.parametrize('above',[False,True])
def test_declared_entry_can_only_close_above_its_list(factory,above):
    m=factory('entry');m.parent(above)
    shown=bool(observe(m))
    assert shown is (not above)

pytestmark = pytest.mark.no_images
