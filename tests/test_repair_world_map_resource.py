import json
import time
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from native_geometry import recorded_geometry
import pytest

from mm_assist.config import AppConfig
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from synthetic_map_place import declared_place

FIX = Path(__file__).parent / 'fixtures/map_memory'


def observation(place='world_bankor_20261014'):
    evidence = json.loads((FIX/f'{place}.json').read_text('utf-8'))
    ui = evidence['ui']
    frame = recorded_geometry(FIX/f'{place}.png')
    snap = ui_stack.UiStackSnap(process_identity={'pid':123,'birth':'declared'}, names=ui['ui_stack_names'], ready=True,
        map_identity=tuple(ui['map_identity']), map_view=ui['map_view'], sampled_ts=time.time())
    return frame, snap


@pytest.mark.parametrize('place', ['world_bankor_20261014', 'world_emain_20261126'])
def test_loaded_world_resource_reaches_independent_localization_without_reclick(monkeypatch, place):
    frame, snap = observation(place)
    win = WindowInfo(0, 'offline', 0, 0, frame.shape[1], frame.shape[0])
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader',
        lambda: SimpleNamespace(read=lambda *a, **kw: replace(snap, sampled_ts=time.time())))
    assert maps._current_map_parameters(frame, win) == 'map_continent'
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **kw: (win, frame))
    monkeypatch.setattr(maps, 'snap', lambda *a, **kw: (win, frame, [], None))
    monkeypatch.setattr(maps, '_click', lambda *a, **kw: pytest.fail('world is already loaded; no ascent'))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    monkeypatch.setattr('mm_assist.nav.map_atlas._map_target_view',
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError('independent localization reached')))
    with pytest.raises(RuntimeError, match='independent localization reached'):
        maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=[], img=frame)


@pytest.mark.parametrize('fault', ['wrong_resource', 'wrong_title', 'town', 'stale', 'unready', 'transition'])
def test_world_proof_rejects_invalid_or_changing_memory(monkeypatch, fault):
    frame, snap = observation()
    fact = dict(snap.map_view)
    if fault == 'wrong_resource': fact['resource_name'] = 'OtherWorld'
    if fault == 'wrong_title': fact['titles'] = {'world': '其他大陸'}
    if fault == 'town': fact.update(map_type=2, resource_name='Bankor')
    snap = replace(snap, map_view=fact, ready=fault != 'unready')
    reads = 0
    def read(**kw):
        nonlocal reads
        reads += 1
        return replace(snap, sampled_ts=time.time()-(10 if fault == 'stale' else 0),
            map_identity=(1,2,3) if fault == 'transition' and reads % 2 == 0 else snap.map_identity)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: SimpleNamespace(read=read))
    win = WindowInfo(0, 'offline', 0, 0, frame.shape[1], frame.shape[0])
    assert maps._current_map_parameters(frame, win) != 'map_continent'


@pytest.mark.parametrize('boundary', ['sample', 'drag'])
@pytest.mark.parametrize('replacement', ['town', 'registered_world'])
def test_resource_change_during_localization_stops_before_input(monkeypatch, boundary, replacement):
    frame, snap = observation()
    changed = False
    def read(**kw):
        fact = snap.map_view
        if changed:
            if replacement == 'town':
                fact = {**fact, 'resource_name': 'Bankor', 'map_type': 2}
            else:
                fact = {**fact, 'resource_name': 'WorldMap@v2'}
        return replace(snap, map_view=fact, sampled_ts=time.time())
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: SimpleNamespace(read=read))
    win = WindowInfo(0, 'offline', 0, 0, frame.shape[1], frame.shape[0])
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **kw: (win, frame))
    monkeypatch.setattr(maps, '_click', lambda *a, **kw: pytest.fail('no ascent'))
    monkeypatch.setattr(maps, '_drag_map', lambda *a, **kw: pytest.fail('changed resource cannot drag'))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    reads=0
    def localize(*args,**kw):
        nonlocal reads
        nonlocal changed
        reads+=1
        fact=declared_place(snap,win)
        if boundary=='sample':changed=True;return fact
        fact['fixture_adapter']='declared_offscreen_and_selected_resource_change'
        fact['rectangles']=[[2200,674,93.6,93.6]];fact['pan']['blockers']=[]
        fact['buttons']['杜巴頓'].update(rect=None,usable=False)
        if reads>1:
            changed=True
            current=read()
            fact['selected_map_view']=ui_stack.selected_map_view(current.map_view)
        return fact
    monkeypatch.setattr('mm_assist.nav.map_atlas._map_target_view', localize)
    with pytest.raises(maps.GuardError, match='地图资源已变化'):
        maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=[], img=frame)
