import copy,json,struct
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import hud_action,system_containers
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.config import load_config
from mm_assist.perception import scene
from test_stp_current_state import monitor,STOP_IDENTITY


@pytest.fixture
def current(monkeypatch):
    data=json.loads((Path(__file__).parent/'fixtures/prefab_controls/native_stop_compass_20261207.json').read_text('utf8'))
    return make_current(monkeypatch,data)


def make_current(monkeypatch,data):
    memory={}
    for f in data['memory_fields']:
        for i,v in enumerate(bytes.fromhex(f['hex'])):memory[f['address']+i]=v
    def read(h,a,n):
        try:return bytes(memory[a+i] for i in range(n))
        except KeyError:return None
    def put(a,fmt,*values):memory.update({a+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    monkeypatch.setattr(process,'read_mem',read)
    monkeypatch.setattr(process,'read_identity',lambda *a:copy.deepcopy(data['identity']))
    monkeypatch.setattr(process,'find_game_pid',lambda:data['identity']['pid'])
    monkeypatch.setattr(system_containers,'resolve_klass',lambda *a:data['framework_klass'])
    monkeypatch.setattr(hud_action,'scan_klass_objects',lambda *a,**kw:pytest.fail('native stop started a heap scan'))
    reader=hud_action.Il2CppHudActionReader();reader._h=1;reader._pid=data['identity']['pid'];reader._ga=data['identity']['module_base']
    monkeypatch.setattr(reader,'_ensure',lambda:True)
    o=_Objects(process.MemorySnapshot(1,reader=read,deadline=float('inf')))
    return reader,o,put,data


def test_actual_compass_state_is_explicitly_not_stop_and_metadata_cache_refreshes(current):
    reader,o,put,data=current
    fact=reader.read_stop_state()
    assert fact['stop_visible'] is False and fact['state']==4 and fact['process_identity']==data['identity']
    action,=data['components']['HudActionComponent'];core,=data['components']['MainButtonStateComponent']
    put(o.field(core,'<MainButtonState>k__BackingField'),'<i',1)
    assert reader.read_stop_state() is None
    put(o.field(core,'<MainButtonState>k__BackingField'),'<i',4)
    assert reader.read_stop_state()['stop_visible'] is False


@pytest.mark.parametrize('geometry',['missing','foreign_ui','current_ui'])
def test_stop_requires_current_geometry_after_logic_and_ui_agree(current,monkeypatch,geometry):
    reader,o,put,data=current
    action,=data['components']['HudActionComponent'];core,=data['components']['MainButtonStateComponent'];hud,=data['components']['HudActionUIComponent']
    put(o.field(action,'lastMainButtonState'),'<i',1)
    put(o.field(core,'<MainButtonState>k__BackingField'),'<i',1)
    frame=None if geometry=='missing' else NS(pid=reader._pid,ui_components=[{'address':hex(hud+(geometry=='foreign_ui'))}])
    monkeypatch.setattr(reader,'_read_current_geometry',lambda *a:frame)
    fact=reader.read_stop_state()
    if geometry=='current_ui':assert fact['stop_visible'] is True and fact['state']==1
    else:assert fact is None


@pytest.mark.parametrize('fault',['mismatch','invalid_state','tween','dirty','destroyed','model','snapshot','identity','selected_process','unverified'])
def test_unready_or_changed_current_stop_is_unknown(current,monkeypatch,fault):
    reader,o,put,data=current
    assert reader.read_stop_state()['stop_visible'] is False
    action,=data['components']['HudActionComponent'];core,=data['components']['MainButtonStateComponent'];hud,=data['components']['HudActionUIComponent']
    if fault=='mismatch':put(o.field(action,'lastMainButtonState'),'<i',1)
    elif fault=='invalid_state':
        put(o.field(action,'lastMainButtonState'),'<i',99);put(o.field(core,'<MainButtonState>k__BackingField'),'<i',99)
    elif fault in ('tween','dirty'):put(o.field(hud,'isTweening' if fault=='tween' else 'isNeedUpdate'),'<B',1)
    elif fault=='destroyed':put(o.field(o.link(hud,'uiResourceScope'),'isDestroyed'),'<B',1)
    elif fault=='model':put(o.field(o.link(o.link(hud,'uiController'),'uiDataCache'),'MainSlotButtons'),'<Q',0)
    elif fault=='snapshot':monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    elif fault=='selected_process':monkeypatch.setattr(process,'find_game_pid',lambda:0)
    elif fault=='unverified':monkeypatch.setattr(process,'read_identity',lambda *a:{**data['identity'],'verified':False})
    else:
        count=[0]
        def identity(*args):
            count[0]+=1;return {**data['identity'],'birth':data['identity']['birth']+(count[0]>1)}
        monkeypatch.setattr(process,'read_identity',identity)
    assert reader.read_stop_state() is None


def test_busy_native_stop_never_starts_another_reader(current,monkeypatch):
    reader,*_=current
    @contextmanager
    def busy(**kw):yield False
    monkeypatch.setattr('mm_assist.memory.il2cpp.ui_memory_read_slot',busy)
    monkeypatch.setattr(reader,'_ensure',lambda:pytest.fail('busy native stop attached another reader'))
    assert reader.read_stop_state() is None


def test_expired_native_stop_budget_does_not_attach(current,monkeypatch):
    reader,*_=current
    monkeypatch.setattr(reader,'_ensure',lambda:pytest.fail('expired native stop attached'))
    assert reader.read_stop_state(max_wall_s=0) is None


@pytest.mark.parametrize('identity',[{}, {**STOP_IDENTITY,'birth':2}])
def test_current_panel_cannot_publish_another_process_stop(monkeypatch,identity):
    mon=monitor(monkeypatch)
    assert mon._params_line(MemSceneInfo(ui_stack_ready=True,memory_process=identity))=='stp=?'
    assert mon.read_stop_sample()['stp']==1


def test_slow_configured_refresh_keeps_native_samples_fresh():
    mon=scene.SceneMonitor(load_config(),action_refresh_s=8)
    try:assert 0 < mon._stop_sampler_min_s <= scene.STOP_SAMPLE_MAX_AGE_S/2
    finally:mon.close()


@pytest.mark.parametrize('state',[1,4])
def test_actual_stop_and_compass_replay_with_real_geometry(monkeypatch,state):
    data=json.loads((Path(__file__).parent/'fixtures/prefab_controls/native_stop_current_20261207.json').read_text('utf8'))
    sample=next(row for row in data['samples'] if row['fact']['state']==state)
    reader,*_=make_current(monkeypatch,{**sample,'identity':sample['fact']['process_identity']})
    assert reader.read_stop_state()==sample['fact']
