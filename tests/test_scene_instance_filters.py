import pytest

from mm_assist.memory.readers import scene


def setup_reader(monkeypatch,kind='SideNavigationUIState'):
    reader=scene.Il2CppSceneReader();reader._h=1
    klass=0x100000000;objects=[0x200000000,klass+8,0x300000000,0x400000000,0x500000000]
    reader._klasses={kind:klass};reader._objs={kind:objects[:]};calls=[]
    def pointer(handle,address):
        calls.append(('ptr',address));return 123 if address==objects[0] else klass
    def active(name,address):calls.append(('live',address));return address!=objects[2]
    monkeypatch.setattr(scene,'read_ptr',pointer)
    monkeypatch.setattr(reader,'_is_live_component',active)
    monkeypatch.setattr(reader,'_off',lambda key:16)
    return reader,objects,calls


def test_state_presence_stops_at_first_live_but_count_visits_all(monkeypatch):
    reader,objects,calls=setup_reader(monkeypatch)
    assert reader._read_ui_state_present('SideNavigationUIState') is True
    assert reader._objs['SideNavigationUIState']==objects[1:4]
    assert [address for method,address in calls if method=='ptr']==objects[:4]
    reader,objects,calls=setup_reader(monkeypatch)
    assert reader._count_ui_state_live('SideNavigationUIState')==2
    assert reader._objs['SideNavigationUIState']==objects[1:]
    assert [address for method,address in calls if method=='ptr']==objects


@pytest.mark.parametrize('method,expected,live_calls',[('_flag_or',False,3),('_flag_first',True,0)])
def test_boolean_readers_keep_distinct_liveness_policies(monkeypatch,method,expected,live_calls):
    kind='EquipmentRepairListUIComponent';reader,objects,calls=setup_reader(monkeypatch,kind)
    reader._objs[kind]=[objects[2],objects[2]+0x10000,objects[3]]
    monkeypatch.setattr(reader,'_is_live_component',lambda name,obj:calls.append(('live',obj)) or obj==objects[3])
    monkeypatch.setattr(scene,'read_u8',lambda handle,address:int(address!=objects[3]+16))
    assert getattr(reader,method)(kind,'flag') is expected
    assert sum(method=='live' for method,_ in calls)==live_calls
    assert reader._objs[kind]==[objects[2],objects[2]+0x10000,objects[3]]


@pytest.mark.parametrize('state',['unresolved','unscanned','empty'])
def test_unknown_instances_are_distinct_from_confirmed_empty(monkeypatch,state):
    kind='SideNavigationUIState';reader,objects,calls=setup_reader(monkeypatch,kind)
    if state=='unresolved':reader._klasses.clear()
    elif state=='unscanned':reader._objs.clear()
    else:reader._objs[kind]=[]
    assert reader._read_ui_state_present(kind) is (False if state=='empty' else None)
    assert reader._count_ui_state_live(kind)==(0 if state=='empty' else None)
    assert reader._flag_or(kind,'flag') is None and reader._flag_first(kind,'flag') is None
    assert not calls


@pytest.mark.parametrize('method',['_flag_or','_flag_first','_count_ui_state_live','_read_craft_hub_category'])
def test_read_error_does_not_commit_partially_pruned_instances(monkeypatch,method):
    kind='CraftingHubUIState';reader,objects,calls=setup_reader(monkeypatch,kind)
    original=scene.read_ptr
    def pointer(handle,address):
        if address==objects[4]:raise OSError('read failed')
        return original(handle,address)
    monkeypatch.setattr(scene,'read_ptr',pointer)
    monkeypatch.setattr(scene,'read_u8',lambda *args:1)
    monkeypatch.setattr(scene,'read_u32',lambda *args:1)
    args=() if method=='_read_craft_hub_category' else (kind,) if method=='_count_ui_state_live' else (kind,'flag')
    with pytest.raises(OSError,match='read failed'):getattr(reader,method)(*args)
    assert reader._objs[kind]==objects
