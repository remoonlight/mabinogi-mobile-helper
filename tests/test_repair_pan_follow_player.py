from native_geometry import fixture_sha256
import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers import map_ui, ui_stack
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from test_map_pan_captured import captured, replay
from test_map_pan_native import town


def test_follow_player_flag_keeps_verified_drag_geometry(captured):
    sample = captured.select('奈麗絲')
    handler = sample['fact']['identity'][10]
    component = captured.o.link(handler, 'mapImageUIComponent')
    captured.put(captured.o.field(component, 'trackAnimationRunning'), '<B', 1)
    diagnostics = {}
    fact = replay(captured, diagnostics)
    assert fact, diagnostics
    assert fact['pan']['following_player'] is True
    assert fact['pan']['enabled'] and len(fact['pan']['blockers']) == 132


@pytest.mark.parametrize('moving', [False, True])
def test_following_map_requires_stable_delayed_pair_before_publishing_pan(monkeypatch, moving):
    now = [0.]
    identity = {'pid': 123, 'birth': 456}
    target = {'profile': 'map_marker', 'src': 'unity_prefab', 'npc_name': '奈麗絲',
              'map_identity': [0x20000, 0x30000, 0x40000],
              'identity': [0x10000 * i for i in range(1, 15)],
              'game_pid': 123, 'process_identity': identity, 'screen_size': [1920, 1440],
              'rectangles': [[100., -880., 94., 94.]],
              'pan': {'following_player': True, 'identity': [0x10000] * 8}}
    calls = []
    def read_marker(*args, **kwargs):
        calls.append(now[0])
        fact = copy.deepcopy(target)
        if moving and len(calls) > 1:
            fact['rectangles'][0][0] += 10
        return fact
    stack = NS(ready=True, error='', names=['MapUIInstance'], map_identity=tuple(target['map_identity']),
               map_view={'declared': True}, process_identity=identity, sampled_ts=time.time())
    reader = NS(read=lambda **kwargs: stack, read_map_marker_ui=read_marker)
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    monkeypatch.setattr(ui_stack, 'selected_map_view', lambda v: v)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda hwnd: 123)
    monkeypatch.setattr(maps.time, 'sleep', lambda n: now.__setitem__(0, now[0] + n))
    result = maps._map_target_view(WindowInfo(123, 'offline', 0, 0, 1920, 1440), npc='奈麗絲', pan=True)
    assert bool(result) is not moving
    assert len(calls) == 2 and calls[1] - calls[0] >= .08


@pytest.mark.parametrize('rect', [[64., -880., 94., 94.], [2400., 2000., 94., 94.],
                                [-900., 1800., 94., 94.]])
def test_far_town_views_pan_toward_same_npc_within_existing_budget(town, rect):
    town.view['rectangles'][0] = rect
    town.view['pan']['following_player'] = True
    result = town.run()
    assert result['ok'] and result['verified']
    assert 1 < len(town.drags) <= 8 and len(town.clicks) == 1


def test_cancel_during_following_map_pair_never_reads_second_geometry(monkeypatch):
    identity = [0x10000] * 8
    calls = []
    reader = NS(read=lambda **kwargs: NS(ready=True, error='', names=['MapUIInstance'],
                                        map_view={'declared': True}),
                read_map_marker_ui=lambda *args, **kwargs:
                    calls.append('read') or {'pan': {'following_player': True, 'identity': identity}})
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    monkeypatch.setattr(ui_stack, 'selected_map_view', lambda v: v)
    monkeypatch.setattr(maps.time, 'sleep', lambda n: calls.append('wait'))
    def abort():
        if 'wait' in calls:
            raise maps.AbortRequested('stop during delayed map observation')
    monkeypatch.setattr(maps, 'check_abort', abort)
    with pytest.raises(maps.AbortRequested):
        maps._map_target_view(WindowInfo(123, 'offline', 0, 0, 1920, 1440), npc='奈麗絲', pan=True)
    assert calls == ['read', 'wait']


@pytest.mark.parametrize('fault', ['', 'changing', 'hidden'])
def test_current_far_south_map_raw_replay_keeps_tracking_separate_from_transition(monkeypatch, fault):
    fixture = Path(__file__).parent / 'fixtures/prefab_controls/map_pan_follow_player_20261208.json'
    source = json.loads(fixture.read_text('utf8'))
    assert source['input_count'] == 0 and source['stop_before'] == source['stop_after']
    assert source['before']['process_identity'] == source['after']['process_identity']
    assert source['before']['map_identity'] == source['after']['map_identity']
    assert source['window_unchanged'] and source['snapshot_validations'] == [[True], [True]]
    assert fixture_sha256(fixture.with_suffix('.png')) == source['image_sha256']
    data = {}
    for row in source['snapshots'][1]:
        for i, value in enumerate(bytes.fromhex(row['hex'])):
            address = row['address'] + i
            assert address not in data or data[address] == value
            data[address] = value
    def read(handle, address, size):
        try:
            return bytes(data[address + i] for i in range(size))
        except KeyError:
            if size == 4096:
                return None
            raise AssertionError(f'unrecorded field {address:#x}/{size}')
    monkeypatch.setattr(process, 'read_mem', read)
    assert len(set(source['uiapi_classes'])) == 1
    monkeypatch.setattr(map_ui, 'resolve_klass', lambda *a: source['uiapi_classes'][0])
    if fault:
        o = _Objects(process.MemorySnapshot(1, deadline=time.perf_counter() + 3))
        state = source['pan_state']
        address = o.field(state['component'], 'IsMapChanging') if fault == 'changing' else o.field(state['data'], 'HideByTransition')
        data[address] = 1
    expected = source['samples'][1]['fact']
    diagnostics = {}
    fact = map_ui.read_map_marker(1, 0, 0, 1920, 1440, stacking=expected['identity'][0],
        map_identity=expected['map_identity'], npc='奈麗絲', pan=True, budget_s=3,
        diagnostics=diagnostics, offsets={k: parse_int(v) for k, v in ui_stack._cfg()['offsets'].items()})
    if fault:
        assert fact is None and diagnostics['error'] == 'map pan transition/binding'
    else:
        assert fact == {k: v for k, v in expected.items() if k not in {'game_pid', 'process_identity'}}
        assert not fact['buttons']['奈麗絲']['usable'] and fact['rectangles'][0][1] < -800
        assert fact['pan']['following_player'] is True
        assert maps._map_pan_step(fact, WindowInfo(**source['window'])) == tuple(source['suggested_pan'])
