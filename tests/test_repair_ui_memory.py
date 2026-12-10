from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import repair_ui
from test_native_network_retry import arena


def synthetic_repair(monkeypatch):
    source,o,put=arena(monkeypatch)
    monkeypatch.setattr(repair_ui,'resolve_klass',lambda *args:source['uiapi_klass'])
    cursor=0x100000000000
    def allocate(size):
        nonlocal cursor
        ptr=cursor;cursor+=size+32;put(ptr,'<'+str(size)+'s',bytes(size));return ptr
    def cstring(value):
        ptr=allocate(160);raw=value.encode('utf8')+b'\0';put(ptr,'<'+str(len(raw))+'s',raw);return ptr
    fields={}
    def obj(kind,values):
        klass=allocate(0x130);put(klass+0x10,'<Q',cstring(kind));table=allocate(len(values)*32)
        put(klass+0x80,'<Q',table);put(klass+0x120,'<H',len(values))
        ptr=allocate(0x180)
        put(ptr,'<Q',klass)
        for i,(key,(fmt,value)) in enumerate(values.items()):
            offset=0x10+i*8;put(table+i*32,'<QQQiI',cstring(key),0,klass,offset,0)
            put(ptr+offset,'<'+fmt,value);fields[ptr,key]=(ptr+offset,fmt)
        return ptr
    def set_field(ptr,key,value):
        address,fmt=fields[ptr,key];put(address,'<'+fmt,value)
    def string(value):
        raw=value.encode('utf-16-le');ptr=obj('String',{});put(ptr+0x10,'<i',len(value));put(ptr+0x14,'<'+str(len(raw))+'s',raw);return ptr
    button=source['fact']['buttons']['重新嘗試']['control'];raw_slot=o.link(button,'uiSlot')
    raw_button=o.ptr(raw_slot+0x28);entry=o.ptr(o.link(raw_button,'Elements')+0x20)
    text=o.link(entry,'Target');put(text+0xe0,'<Q',string(repair_ui.EQUIPPED))
    scope=obj('UIResourceScope',{'isDestroyed':('?',False)})
    group=obj('SourceGroup',{})
    price=obj('ButtonWithPriceSlot',{'<ButtonSlot>k__BackingField':('Q',raw_slot)})
    control=obj('ButtonWithPriceControl',{'uiSlot':('Q',price),'buttonControl':('Q',button)})
    slot=obj('EquipmentRepairUISlot',{'<RepairEquippedEquipmentsButton>k__BackingField':('Q',price),'<Sources>k__BackingField':('Q',group)})
    data=obj('EquipmentRepairUIData',{'CanRepairEquippedEquipments':('?',True)})
    ui=obj('EquipmentRepairUI',{'uiSlot':('Q',slot),'uiData':('Q',data),'equippedEquipmentButtonControl':('Q',control)})
    component=obj('EquipmentRepairUIComponent',{'ui':('Q',ui),'resourceScope':('Q',scope),'uiData':('Q',data),'sourceGroup':('Q',group)})
    instance=obj('EquipmentRepairUIInstance',{'ui':('Q',ui),'equipmentRepairUIComponent':('Q',component)})
    stacking=source['fact']['identity'][0];players=o.ptr(stacking+0x18);array=o.ptr(players+0x10);player=None
    for i in range(o.integer(players+0x1c)):
        candidate=o.ptr(array+0x20+i*8)
        if o.name(candidate)=='UIStackingPlayer' and o.ptr(candidate+0x28)==source['fact']['identity'][1]:player=candidate
    assert player
    put(player+0x28,'<Q',instance)
    return NS(source=source,o=o,put=put,set=set_field,obj=obj,scope=scope,ui=ui,component=component,
              slot=slot,price=price,control=control,data=data,player=player,instance=instance,
              identity=[stacking,instance,component,ui,slot,data,button])


def test_declared_synthetic_owner_reuses_recorded_button_geometry(monkeypatch):
    state=synthetic_repair(monkeypatch)
    native=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2)
    assert native and native['present'] and native['identity']==state.identity
    hit=native['buttons'][repair_ui.EQUIPPED];recorded=state.source['fact']['buttons']['重新嘗試']
    assert hit['rect']==recorded['rect'] and hit['usable'] and hit['caption']==repair_ui.EQUIPPED
    assert hit['control']==recorded['control']


@pytest.mark.parametrize('fault',['destroyed','owner','model','source','price','slot','caption','covered'])
def test_broken_owner_or_model_cannot_publish_equipped_geometry(monkeypatch,fault):
    s=synthetic_repair(monkeypatch)
    if fault=='destroyed':s.set(s.scope,'isDestroyed',True)
    elif fault=='owner':s.set(s.component,'ui',0)
    elif fault=='model':s.set(s.component,'uiData',0)
    elif fault=='source':s.set(s.component,'sourceGroup',0)
    elif fault=='price':s.set(s.slot,'<RepairEquippedEquipmentsButton>k__BackingField',0)
    elif fault=='slot':s.set(s.price,'<ButtonSlot>k__BackingField',0)
    elif fault=='caption':
        raw=s.o.ptr(s.o.link(s.identity[-1],'uiSlot')+0x28);entry=s.o.ptr(s.o.link(raw,'Elements')+0x20)
        text=s.o.link(entry,'Target');s.put(s.o.ptr(text+0xe0)+0x14,'<H',ord('错'))
    else:
        original=repair_ui._ui_instances
        def covered(*args,**kwargs):
            stacking,instances=original(*args,**kwargs);return stacking,{**instances,'UnknownCover':0x123456}
        monkeypatch.setattr(repair_ui,'_ui_instances',covered)
    diagnostics={}
    assert repair_ui.read_repair(1,1,1,1920,1440,budget_s=2,diagnostics=diagnostics) is None
    assert diagnostics.get('error')


def test_disabled_model_retains_page_but_never_enables_button(monkeypatch):
    state=synthetic_repair(monkeypatch);state.set(state.data,'CanRepairEquippedEquipments',False)
    native=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2)
    assert native['present'] and native['buttons'][repair_ui.EQUIPPED]['present']
    assert not native['buttons'][repair_ui.EQUIPPED]['usable']


def test_current_nonrepair_player_proves_only_inactive_page(monkeypatch):
    source,_,_=arena(monkeypatch)
    monkeypatch.setattr(repair_ui,'resolve_klass',lambda *args:source['uiapi_klass'])
    native=repair_ui.read_repair(1,1,1,1920,1440,budget_s=2)
    assert native['present'] is False and native['buttons']=={}
    assert native['identity']==source['fact']['identity'][:1]


def test_snapshot_owner_change_invalidates_otherwise_valid_button(monkeypatch):
    state=synthetic_repair(monkeypatch)
    snapshot=process.MemorySnapshot
    def changed(*args,**kwargs):
        current=snapshot(*args,**kwargs);validate=current.validate
        def finish(diagnostics=None):
            state.put(state.player+0x28,'<Q',state.source['fact']['identity'][1]);return validate(diagnostics)
        current.validate=finish
        return current
    monkeypatch.setattr(repair_ui,'MemorySnapshot',changed)
    assert repair_ui.read_repair(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('fault',['','unsupported','changed','foreign'])
def test_public_reader_keeps_build_and_process_guards(monkeypatch,fault):
    from mm_assist.memory.readers import ui_stack
    from mm_assist.memory.readers.button_hits import load_config
    synthetic_repair(monkeypatch)
    reader=ui_stack.Il2CppUiStackReader();reader._h=reader._ga=1;reader._pid=77
    build=load_config()['world_geometry_builds'][0];calls=[]
    def identity(*args):
        calls.append(1)
        return {'pid':77,'birth':2 if fault=='changed' and len(calls)>1 else 1,
                'build_id':'unsupported' if fault=='unsupported' else build}
    monkeypatch.setattr(ui_stack,'read_identity',identity)
    monkeypatch.setattr(ui_stack,'find_game_pid',lambda:88 if fault=='foreign' else 77)
    diagnostics={}
    try:
        native=reader.read_repair_ui(1920,1440,diagnostics=diagnostics)
        if fault:
            assert native is None and diagnostics.get('error')
        else:
            assert native['present'] and native['game_pid']==77 and native['process_identity']==identity()
    finally:reader._h=None
