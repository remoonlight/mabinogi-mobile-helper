from dataclasses import replace
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from test_map_native_stop import setup_wait


def observations(monkeypatch, names):
    monkeypatch.setattr(maps.time, 'time', lambda: 100.)
    monkeypatch.setattr(process, 'pid_from_hwnd', lambda hwnd: 101)
    identity = {'pid': 101, 'birth': 7, 'verified': True}
    first = ui_stack.UiStackSnap(names=names, ready=True, sampled_ts=100., process_identity=identity)
    stop = {'game_pid': 101, 'process_identity': identity, 'stop_visible': False}
    return first, stop, NS(hwnd=123, width=1920, height=1440)


def observe(first, second, stop, win):
    samples = iter([first, second])
    return maps._arrival_observation(NS(read=lambda **kw: next(samples)),
        NS(read_stop_state=lambda **kw: stop), win)


@pytest.mark.parametrize('name', ['DialogueInteractionUIState', 'DialoguePlayerComponent', 'SkipButtonUIState'])
@pytest.mark.parametrize('moving', [False, True, None])
def test_dialog_arrival_reads_current_stack_without_text(monkeypatch, name, moving):
    first, stop, win = observations(monkeypatch, ['HudUIStepState', name])
    stop['stop_visible'] = moving
    assert observe(first, first, stop, win) == ('dialog', moving)


@pytest.mark.parametrize('fault', ['unready', 'error', 'identity', 'unverified', 'pid', 'no_identity',
    'names', 'old', 'future', 'nan', 'covered', 'unknown_popup'])
def test_unready_foreign_changed_or_covered_stack_cannot_finish_arrival(monkeypatch, fault):
    first, stop, win = observations(monkeypatch, ['DialogueInteractionUIState'])
    second = replace(first)
    if fault == 'unready': second.ready = False
    elif fault == 'error': second.error = 'stack_read_reused'
    elif fault == 'identity': second.process_identity = {**first.process_identity, 'birth': 8}
    elif fault in ('unverified', 'pid'):
        first.process_identity = second.process_identity = {**first.process_identity,
            **({'verified': False} if fault == 'unverified' else {'pid': 999})}
    elif fault == 'no_identity': first.process_identity = second.process_identity = {}
    elif fault == 'names': second.names = ['HudUIStepState']
    elif fault in ('old', 'future', 'nan'):
        first.sampled_ts = {'old': 90., 'future': 101., 'nan': float('nan')}[fault]
    elif fault in ('covered', 'unknown_popup'):
        first.names = second.names = first.names + [
            'ClickShieldUIState' if fault == 'covered' else 'UnknownPopupUIState']
    node, moving = observe(first, second, stop, win)
    assert node == '' and moving is not True


@pytest.mark.parametrize('confirmed', [False, True])
def test_empty_stack_requires_two_confirmed_samples_and_known_stop(monkeypatch, confirmed):
    first, stop, win = observations(monkeypatch, [])
    first.empty_confirmed = confirmed
    assert observe(first, first, stop, win) == ('hud' if confirmed else '', False)
    assert observe(first, replace(first, empty_confirmed=False), stop, win) == ('', False)


@pytest.mark.parametrize('fault', ['missing', 'pid', 'birth', 'type'])
def test_stop_value_requires_the_same_current_process(monkeypatch, fault):
    first, stop, win = observations(monkeypatch, ['HudUIStepState'])
    if fault == 'missing': stop = None
    elif fault == 'pid': stop['game_pid'] = 999
    elif fault == 'birth': stop['process_identity'] = {**first.process_identity, 'birth': 8}
    else: stop['stop_visible'] = 0
    assert observe(first, first, stop, win) == ('', None)


@pytest.mark.parametrize('fault', ['', 'identity', 'resource', 'covered', 'missing'])
def test_map_observation_tracks_current_listener_ownership(monkeypatch, fault):
    first, stop, win = observations(monkeypatch, ['MapUIInstance'])
    first.map_identity = (100001, 100002, 100003)
    first.map_view = {'map_type': 2, 'resource_name': 'Dunbarton'}
    second = replace(first)
    if fault == 'identity': second.map_identity = (100004, 100002, 100003)
    elif fault == 'resource': second.map_view = {**first.map_view, 'resource_name': 'Bankor'}
    elif fault == 'covered': first.names = second.names = first.names + ['UnknownPopupUIState']
    elif fault == 'missing': first.map_identity = second.map_identity = None
    assert observe(first, second, stop, win) == ('map' if not fault else '', False)


def test_wait_does_not_use_screenshot_ocr_or_legacy_scene_scans(monkeypatch):
    win, wall, calls = setup_wait(monkeypatch, value=True, dialog_at=1)
    def forbidden(*a, **kw): pytest.fail('arrival must use current native facts')
    for name in ('snap',):
        monkeypatch.setattr(maps, name, forbidden)
    monkeypatch.setattr('mm_assist.memory.readers.scene.Il2CppSceneReader', forbidden)
    result = maps.wait_stop_then_dialog(None, win, timeout_s=3)
    assert result[0:2] == (True, 'dialog') and wall[0] >= 1
    assert calls['snap'] == 0 and calls['stop_close'] == calls['scene_close'] == 1


@pytest.mark.parametrize('fault', ['', 'disabled', 'foreign_owner', 'missing'])
def test_wait_closes_map_once_using_native_geometry(monkeypatch, fault):
    win, wall, _ = setup_wait(monkeypatch)
    clicks = []
    fact = {'profile': 'map_controls', 'src': 'unity_prefab', 'screen_size': [1920, 1440],
        'identity': list(range(100000, 100009)), 'map_identity': list(range(100001, 100004)),
        'buttons': {'關閉': {'present': True, 'usable': fault != 'disabled', 'rect': [1800, 20, 40, 40]}}}
    if fault == 'foreign_owner': fact['map_identity'] = [100002, 100003, 100004]
    if fault == 'missing': fact = None
    def resolve(**kw):
        assert kw['native_only'] and kw['client_size'] == (1920, 1440)
        return NS(node='map', mmml_view=fact)
    monkeypatch.setattr(maps, '_arrival_observation', lambda *a: ('map', False))
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation', resolve)
    monkeypatch.setattr(maps, '_click', lambda w, x, y: clicks.append((x, y)))
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **kw: pytest.fail('image fallback'))
    result = maps.wait_stop_then_dialog(None, win, timeout_s=2)
    assert not result[0] and wall[0] >= 2
    assert clicks == ([] if fault else [(1820, 40)])
