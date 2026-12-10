import copy
import time

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.config import AppConfig
from mm_assist.life_execute import ui_logic
from mm_assist.memory.readers import ui_stack
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from test_cloud_header_native import current_map
from test_hud_map_native import model, visible, install_reader


@pytest.fixture
def navigation(monkeypatch):
    frame = ClientGeometry((1440, 1920))
    win = WindowInfo(0, 'declared', 0, 0, 1920, 1440)
    clock, captures, clicks, options = [0.], [], [], []
    monkeypatch.setattr(maps.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(maps.time, 'sleep', lambda seconds: clock.__setitem__(0, clock[0]+seconds))
    monkeypatch.setattr(maps, '_map_ui_settle', lambda *a: .5)
    monkeypatch.setattr(maps, '_grab_map_frame',
                        lambda *a, **k: captures.append(clock[0]) or (win, frame))
    monkeypatch.setattr(maps, 'dismiss_pre_map_blockers', lambda *a: win)
    monkeypatch.setattr(maps, '_focus_for_map_open', lambda *a: True)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    monkeypatch.setattr(maps, '_click_map_open',
                        lambda w, x, y, **k: clicks.append((x, y, k)) or 'ok')
    original = ui_logic.resolve_navigation

    def resolve(*args, **kwargs):
        options.append(kwargs)
        return original(*args, **kwargs)

    monkeypatch.setattr(ui_logic, 'resolve_navigation', resolve)
    def forbidden(*args, **kwargs):
        pytest.fail('map opening used OCR or image classification')
    monkeypatch.setattr(maps, 'snap', forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    return win, frame, clock, captures, clicks, options


@pytest.mark.parametrize('label', ['cloud', 'current', 'continent', 'laert'])
@pytest.mark.parametrize('skip_precheck', [False, True])
def test_open_map_accepts_current_paired_map_without_ocr_or_another_click(navigation, monkeypatch, label, skip_precheck):
    win, frame, clock, captures, clicks, options = navigation
    fact, identity = current_map(label)
    reader = type('Reader', (), {'read': lambda self, **k: ui_stack.UiStackSnap(
        names=['MapUIInstance'], ready=True, sampled_ts=time.time(), map_identity=tuple(identity),
        map_view=copy.deepcopy(fact.map_view), process_identity={'pid': 123, 'birth': 'declared'})})()
    monkeypatch.setattr(ui_stack, 'shared_ui_stack_reader', lambda: reader)
    result = maps.open_map(AppConfig(), win, settle=0, skip_precheck=skip_precheck)
    assert result.state == 'map' and result.lines == [] and result.blob == ''
    assert clicks == [] and len(captures) == 1
    assert options and all(row.get('native_only') is True for row in options)


@pytest.mark.parametrize('fault', ['', 'stale', 'covered', 'process_changed', 'resource_changed'])
def test_open_map_clicks_native_minimap_once_then_waits_for_paired_map(
        navigation, model, monkeypatch, fault):
    win, frame, clock, captures, clicks, options = navigation
    visible(model)
    reader = install_reader(model, monkeypatch)
    hud = reader.read
    fact, identity = current_map('cloud')
    reads = []

    def read(**kwargs):
        if not clicks or clock[0] < .24:
            return hud(**kwargs)
        reads.append(clock[0])
        snap = ui_stack.UiStackSnap(names=['MapUIInstance'], ready=True, sampled_ts=time.time(),
            map_identity=tuple(identity), map_view=copy.deepcopy(fact.map_view),
            process_identity=model.source['before']['process_identity'])
        if fault == 'stale':
            snap.sampled_ts -= 10
        elif fault == 'covered':
            snap.names.append('UnknownPopupUIState')
        elif fault == 'process_changed' and len(reads) % 2 == 0:
            snap.process_identity = {**snap.process_identity, 'birth': 'changed'}
        elif fault == 'resource_changed' and len(reads) % 2 == 0:
            snap.map_view['resource_name'] = 'other'
        return snap

    monkeypatch.setattr(reader, 'read', read)
    result = maps.open_map(AppConfig(), win, settle=0, skip_precheck=True)
    assert result.state == ('unknown' if fault else 'map')
    assert clicks == [(1870, 204, {'hold_s': .10})]
    assert reads and captures == sorted(captures) and len(captures) >= 3
    assert clock[0] <= .5
    assert options and all(row.get('native_only') is True for row in options)


@pytest.mark.parametrize('outcome', ['refused', 'cancelled'])
def test_refusal_or_cancellation_never_retries_the_map_input(navigation, model, monkeypatch, outcome):
    from mm_assist.safety.input import AbortRequested
    win, frame, clock, captures, clicks, options = navigation
    visible(model)
    install_reader(model, monkeypatch)
    if outcome == 'refused':
        monkeypatch.setattr(maps, '_click_map_open',
                            lambda *a, **k: clicks.append('refused') or 'refused')
        assert maps.open_map(AppConfig(), win, settle=0, skip_precheck=True).state == 'unknown'
    else:
        def abort():
            raise AbortRequested('manual pause')
        monkeypatch.setattr('mm_assist.nav.compat.check_abort', abort)
        with pytest.raises(AbortRequested, match='manual pause'):
            maps.open_map(AppConfig(), win, settle=0, skip_precheck=True)
    assert len(clicks) == len(captures) == 1 and clock[0] == 0
