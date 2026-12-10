import threading
import json
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.perception import scene
from mm_assist.perception.ui_fine import HudActionSummary
from mm_assist.memory.readers import hud_action as hud
from mm_assist.memory.readers import system_containers


def current_stop_reader(monkeypatch):
    from mm_assist.memory import process
    from mm_assist.memory.readers.living_skill_ui import _Objects
    source = json.loads((Path(__file__).parent/'fixtures/prefab_controls/current_hud_stop_20261206.json').read_text(encoding='utf8'))
    data = {}
    for field in source['memory_fields']:
        for index, value in enumerate(bytes.fromhex(field['hex'])):
            address = field['address']+index
            assert address not in data or data[address] == value
            data[address] = value
    def read(handle, address, size):
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    def put(address, fmt, *values):
        data.update({address+i: value for i, value in enumerate(struct.pack(fmt, *values))})
    monkeypatch.setattr(process, 'read_mem', read)
    monkeypatch.setattr(process, 'read_identity', lambda *a: source['identity'])
    monkeypatch.setattr(process, 'find_game_pid', lambda: source['identity']['pid'])
    monkeypatch.setattr(system_containers, 'resolve_klass', lambda *a: source['framework_klass'])
    monkeypatch.setattr(hud, 'scan_klass_objects', lambda *a, **k: pytest.fail('heap scan ran'))
    reader = hud.Il2CppHudActionReader()
    reader._h, reader._ga, reader._pid = 1, source['identity']['module_base'], source['identity']['pid']
    monkeypatch.setattr(reader, '_ensure', lambda: True)
    o = _Objects(process.MemorySnapshot(1, reader=read, deadline=float('inf')))
    root = o.ptr(o.ptr(source['framework_klass']+0xb8))
    containers = o.link(root, '<ComponentInvoker>k__BackingField')
    return reader, o, put, source, containers


def test_current_stop_reads_bound_geometry_and_refreshes_state_after_metadata_cache(monkeypatch):
    reader, o, put, source, containers = current_stop_reader(monkeypatch)
    first = reader.capture(need_rect=False, stop_on_strong=True)
    assert first is not None and first.errors == []
    assert first.buttons[0].to_dict() == source['fact']['buttons'][0]
    assert first.ui_components == source['fact']['ui_components']
    from mm_assist.perception.ui_fine import summarize_hud_action
    assert summarize_hud_action(first).stop_visible is True
    offset, _, _ = reader._current_fields[1]['HudActionComponent']
    action = o.ptr(containers+offset)
    state = o.field(action, 'lastMainButtonState')
    put(state, '<i', 0)
    assert reader.capture(need_rect=False, stop_on_strong=True) is None
    put(state, '<i', 1)
    button = first.buttons[0].button_addr
    enabled = o.field(button, 'enabled')
    put(enabled, '<B', 0)
    assert reader.capture(need_rect=False, stop_on_strong=True) is None
    put(enabled, '<B', 1)
    assert reader.capture(need_rect=False, stop_on_strong=True).buttons[0].to_dict() == first.buttons[0].to_dict()


@pytest.mark.parametrize('fault', ['slot', 'model', 'scope', 'graphic', 'dirty'])
def test_current_stop_rejects_unbound_or_unready_control(monkeypatch, fault):
    reader, o, put, _, _ = current_stop_reader(monkeypatch)
    first = reader.capture(need_rect=False, stop_on_strong=True)
    assert first is not None
    current = first.buttons[0].address
    base = o.link(current, 'baseControl')
    if fault == 'slot':put(o.field(base, '<CurrentSlot>k__BackingField'), '<Q', 0)
    elif fault == 'model':put(o.field(current, '<HudActionSheetId>k__BackingField'), '<i', -1)
    else:
        button = first.buttons[0].button_addr
        raw = o.ptr(o.link(button, 'uiSlot')+0x28)
        graphic = o.link(raw, 'RaycastTarget')
        if fault == 'graphic':put(o.ptr(graphic+0x10)+0x39, '<B', 0)
        elif fault == 'dirty':
            transform = o.ptr(graphic+0x60)
            put(o.ptr(transform+0x10)+0xf1, '<B', 1)
        else:
            hud_object = int(first.ui_components[0]['address'], 16)
            controller = o.link(hud_object, 'uiController')
            put(o.field(controller, 'resourceScope'), '<Q', 0)
    assert reader.capture(need_rect=False, stop_on_strong=True) is None


def test_current_stop_rejects_cached_metadata_mutation(monkeypatch):
    reader, _, put, _, _ = current_stop_reader(monkeypatch)
    assert reader.capture(need_rect=False, stop_on_strong=True) is not None
    _, address, _ = reader._current_fields[1]['HudActionUIComponent']
    put(address+24, '<i', 16)
    assert reader.capture(need_rect=False, stop_on_strong=True) is None


def test_current_stop_rejects_process_change_and_unstable_snapshot(monkeypatch):
    from mm_assist.memory import process
    reader, _, _, source, _ = current_stop_reader(monkeypatch)
    calls = []
    def identity(*args):
        calls.append(1)
        return source['identity'] if len(calls) == 1 else {**source['identity'], 'birth': 0}
    monkeypatch.setattr(process, 'read_identity', identity)
    assert reader.capture(need_rect=False, stop_on_strong=True) is None
    assert len(calls) == 2
    monkeypatch.setattr(process, 'read_identity', lambda *args: source['identity'])
    validated = []
    monkeypatch.setattr(process.MemorySnapshot, 'validate', lambda *args: validated.append(True) or False)
    assert reader.capture(need_rect=False, stop_on_strong=True) is None
    assert validated == [True]


@pytest.mark.parametrize('names', [(), ('HudUIStepState',), ('SideNavigationUIState',), ('AlteringFacilityPopupUIInstance',)])
def test_visible_stop_not_forced_zero_by_menu_or_facility(names):
    ms = MemSceneInfo(menu_open=True, ui_stack_ready=True, ui_stack_names=names)
    assert scene.format_ui_params(ms, action=HudActionSummary(stop_visible=True)) == 'stp=1'


STOP_IDENTITY = {'pid': 101, 'birth': 1, 'verified': True}


def native_fact(value):
    return {'stop_visible': value, 'game_pid': 101, 'process_identity': dict(STOP_IDENTITY)} if type(value) is bool else None


def monitor(monkeypatch):
    mon = object.__new__(scene.SceneMonitor)
    mon._icon_lock = threading.Lock()
    mon._stop_mem, mon._stop_mem_last_ts = True, 99.9
    mon._stop_identity = dict(STOP_IDENTITY)
    mon._action_summary = HudActionSummary(stop_visible=False)
    mon._action_last_ts = 90.
    mon._action_reader = None
    mon._icon_summary = None
    mon._stop_sampler_busy = False
    mon._stop_sampler_target = SimpleNamespace(hwnd=123)
    mon._stop_sampler_generation = 0
    mon._stop_sampler_closed = False
    mon._stop_sampler_wake = threading.Event()
    mon._stop_sampler_thread = None
    mon.last_ms = SimpleNamespace(ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    monkeypatch.setattr(scene.time, 'time', lambda: 100.)
    return mon


def test_old_memory_zero_cannot_hide_current_stop_mem(monkeypatch):
    mon = monitor(monkeypatch)
    ms = MemSceneInfo(menu_open=False, ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    assert mon._params_line(ms) == 'stp=1'


def test_all_sources_expired_remain_unknown_instead_of_idle(monkeypatch):
    mon = monitor(monkeypatch)
    mon._stop_mem_last_ts = 90.
    ms = MemSceneInfo(menu_open=False, ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    assert mon._params_line(ms) == 'stp=?'


def test_fresh_memory_still_has_priority_and_future_source_is_rejected(monkeypatch):
    mon = monitor(monkeypatch)
    ms = MemSceneInfo(menu_open=False, ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    mon._stop_mem, mon._stop_mem_last_ts = False, 99.9
    assert mon._params_line(ms) == 'stp=0'
    mon._stop_mem_last_ts = 101.
    assert mon._params_line(ms) == 'stp=?'


def test_late_native_result_cannot_replace_newer_reading(monkeypatch):
    mon = monitor(monkeypatch)
    mon._apply_stop_sample(native_fact(False), sampled_at=90.)
    assert mon._stop_mem is True and mon._stop_mem_last_ts == 99.9




@pytest.mark.parametrize('error', [False, True])
def test_memory_refresh_failure_does_not_renew_old_zero(monkeypatch, error):
    mon = monitor(monkeypatch)
    mon._stop_mem, mon._stop_mem_last_ts = False, 90.
    def read(**kwargs):
        if error:
            raise RuntimeError('reader unavailable')
        return None
    mon._action_reader = SimpleNamespace(read_stop_state=read)
    monkeypatch.setattr('mm_assist.platform.window.refresh_window', lambda w: w)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda h: 101)
    fact = mon._sample_stop_native_now(SimpleNamespace(hwnd=123, width=1920, height=1440))
    mon._apply_stop_sample(fact)
    assert mon._stop_mem_last_ts == 90.
    assert mon._params_line(MemSceneInfo(menu_open=False, ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))) == 'stp=?'


def test_native_worker_runs_even_with_known_memory_and_exits(monkeypatch):
    mon = monitor(monkeypatch)
    mon._stop_sampler_min_s = .5
    mon._stop_sampler_busy = False
    sampled = threading.Event()
    completed = threading.Event()
    def sample(win):
        sampled.set()
        return native_fact(True)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    original_apply = mon._apply_stop_sample
    def apply(*args, **kwargs):
        original_apply(*args, **kwargs)
        completed.set()
    monkeypatch.setattr(mon, '_apply_stop_sample', apply)
    original = threading.Thread
    workers = []
    def thread(*args, **kwargs):
        worker = original(*args, **kwargs)
        workers.append(worker)
        return worker
    monkeypatch.setattr(threading, 'Thread', thread)
    mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
    try:
        assert sampled.wait(1) and completed.wait(1)
        assert mon._stop_mem_last_ts == 100.
    finally:

        mon._close_stop_sampler()
    for worker in workers:
        worker.join(1)
        assert not worker.is_alive()
    assert len(workers) == 1 and not mon._stop_sampler_busy


def test_expired_state_payload_cannot_complete_running_gather(monkeypatch):
    from mm_assist.perception.state_ui import build_state_ui_payload
    from mm_assist.life_plan.action_finish import IdleSegments, StpSample
    mon = monitor(monkeypatch)
    ms = MemSceneInfo(menu_open=False, ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    mon._stop_mem_last_ts = 90.
    payload = build_state_ui_payload(SimpleNamespace(ui='hud', ui_params=mon._params_line(ms)),
                                     ms, pid=123, now=100.)
    assert payload['stp'] is None
    idle = IdleSegments()
    assert not idle.observe(StpSample(0, 99., 123, True), now=10.)
    assert not idle.observe(StpSample(payload['stp'], 100., 123, True), now=15.)
    assert idle.zero_since is None
