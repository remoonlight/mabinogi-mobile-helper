import json
import os
import struct
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import game_phase as gp, living_skill_ui


def replay(monkeypatch, phase):
    source = json.loads((Path(__file__).parent/'fixtures/game_phases_20261211.json').read_bytes())
    row = source['samples'][phase]
    data = {}
    for field in row['fields']:
        for i, byte in enumerate(bytes.fromhex(field['hex'])):
            address = field['address']+i
            assert address not in data or data[address] == byte
            data[address] = byte
    def read(handle, address, size):
        try:
            return bytes(data[address+i] for i in range(size))
        except KeyError:
            return None
    def write(address, fmt, value):
        for i, byte in enumerate(struct.pack(fmt, value)):
            data[address+i] = byte
    monkeypatch.setattr(living_skill_ui, '_FIELD_LAYOUT_CACHE', {})
    snapshot = process.MemorySnapshot(1, reader=read, deadline=time.perf_counter()+2)
    return NS(row=row, snapshot=snapshot, write=write, rva=source['presentation_rva'],
              observe=lambda: gp.read_current_phase(snapshot, row['identity']['module_base'], source['presentation_rva']))


@pytest.mark.parametrize('phase', ['title', 'character_select', 'in_game'])
def test_captured_current_instances_identify_all_three_pages(monkeypatch, phase):
    m = replay(monkeypatch, phase)
    actual, root = m.observe()
    assert actual == phase and root == m.row['root']


@pytest.mark.parametrize('fault', ['inactive', 'wrong_owner', 'invalid_flag', 'changed'])
def test_stale_or_changing_title_never_falls_back_to_old_hud(monkeypatch, fault):
    m = replay(monkeypatch, 'title')
    row = next(r for r in m.row['rows'] if r['name'] == 'TitleUIInstance')
    if fault == 'inactive':
        m.write(row['handle']+row['layout']['<Status>k__BackingField'], '<i', 3)
        assert m.observe()[0] == 'loading'
        return
    if fault == 'wrong_owner':
        m.write(m.row['service']+40, '<Q', 0)
    elif fault == 'invalid_flag':
        m.write(row['character']['address']+72, '<B', 2)
    else:
        monkeypatch.setattr(m.snapshot, 'validate', lambda: False)
    with pytest.raises(ValueError):
        m.observe()


def test_process_exit_and_same_pid_reuse_close_old_handles(monkeypatch):
    state = dict(pid=None, birth=1, phase='title', alive={})
    opened, closed = [], []
    def open_handle(pid):
        handle = 100+len(opened)
        opened.append(handle)
        state['alive'][handle] = True
        return handle
    monkeypatch.setattr(gp, 'find_game_pid', lambda **k: state['pid'])
    monkeypatch.setattr(gp, 'process_handle_alive', lambda h: state['alive'].get(h, False))
    monkeypatch.setattr(gp, 'open_process', open_handle)
    monkeypatch.setattr(gp, 'close_handle', closed.append)
    monkeypatch.setattr(gp, 'module_base', lambda *a: 1000)
    monkeypatch.setattr(gp, 'read_identity', lambda h,p: dict(pid=p,birth=state['birth'],verified=True))
    monkeypatch.setattr(gp, 'read_current_phase', lambda *a: (state['phase'], 2000))
    monkeypatch.setattr(gp, 'ui_memory_read_slot', lambda **k: nullcontext(True))
    reader = gp.GamePhaseReader()
    assert reader.read().phase == 'waiting_process' and opened == []
    state['pid'] = 7
    assert reader.read().token == (7,1,'title')
    state['phase'] = 'character_select'
    assert reader.read().token == (7,1,'character_select') and len(opened) == 1
    state['alive'][100] = False
    state['pid'] = None
    assert reader.read().phase == 'waiting_process' and closed == [100]
    state.update(pid=7,birth=2,phase='in_game')
    assert reader.read().token == (7,2,'in_game') and opened == [100,101]
    state['alive'][101] = False
    state['birth'] = 3
    assert reader.read().token == (7,3,'in_game') and closed == [100,101]
    reader.close()
    assert closed == [100,101,102]


def test_missing_window_does_not_read_any_game_process(monkeypatch):
    reader = gp.GamePhaseReader()
    monkeypatch.setattr(gp, 'find_game_pid', lambda **k: pytest.fail('dead window must wait'))
    assert reader.read(hwnd=0).phase == 'waiting_process'


def test_previous_generation_icon_worker_cannot_restore_old_readings(monkeypatch):
    import threading
    from mm_assist.config import load_config
    from mm_assist.perception.scene import SceneMonitor
    from mm_assist.memory.readers import hud_icons
    from mm_assist.perception import ui_fine
    entered, release = threading.Event(), threading.Event()
    closed = []
    class Reader:
        def capture(self, **kwargs):
            entered.set()
            assert release.wait(2)
            return object()
        def close(self):
            closed.append(True)
    monkeypatch.setattr(hud_icons, 'Il2CppHudMainIconsReader', Reader)
    monkeypatch.setattr(ui_fine, 'summarize_hud_icons', lambda frame: 'old-process')
    mon = SceneMonitor(load_config())
    threads = []
    original = threading.Thread
    def thread(*args, **kwargs):
        worker = original(*args, **kwargs)
        threads.append(worker)
        return worker
    monkeypatch.setattr(threading, 'Thread', thread)
    try:
        mon._refresh_icons()
        assert entered.wait(1)
        mon._reset_world()
        release.set()
        threads[0].join(2)
        assert not threads[0].is_alive()
        assert mon._icon_summary is None and mon._icon_reader is None and closed == [True]
    finally:
        release.set()
        mon.close()


@pytest.mark.parametrize('phase', ['title','character_select','waiting_process','unknown','loading'])
def test_frontend_tick_clears_world_and_never_reads_inventory_position_or_stop(monkeypatch, phase):
    from mm_assist.config import load_config
    from mm_assist.perception.scene import SceneMonitor, SceneSnapshot
    from mm_assist.perception.state_ui import build_state_ui_payload
    from mm_assist.jobs.state_watch import build_watch_ready_payload, watch_ready_refuse_reason, format_mem_panel
    mon = SceneMonitor(load_config())
    mon._phase_token = (7,1,'in_game')
    mon.last = SceneSnapshot(ui='hud', mem_xy=(10,20),geo='杜巴頓')
    mon._scene_mem._cache = object()
    mon._stop_mem = True
    mon._stop_identity = {'pid':7,'birth':1}
    mon._action_summary = object()
    monkeypatch.setattr(mon, '_read_game_phase', lambda w: gp.GamePhase(phase, {'pid':7,'birth':1}))
    def forbidden(*a,**k):
        pytest.fail('frontend read world memory')
    monkeypatch.setattr(mon._mem, 'read', forbidden)
    monkeypatch.setattr(mon, '_stack_snap', forbidden)
    monkeypatch.setattr(mon, '_refresh_icons', forbidden)
    monkeypatch.setattr(mon, '_sample_stop_native_now', forbidden)
    try:
        snap = mon.tick_lean(NS(hwnd=123))
        assert snap.game_phase == phase and snap.mem_xy is None and snap.geo == '未知'
        assert mon.last_ms is None and mon._scene_mem._cache is None
        assert mon._stop_mem is None and mon._stop_identity is None and mon._action_summary is None
        payload = build_state_ui_payload(snap, mon.last_ms)
        assert payload['family'] == 'unknown' and payload['stp'] is None
        ready = build_watch_ready_payload(mon, tick_completed=True)
        assert watch_ready_refuse_reason(ready, for_page_nav=True) == 'watch_game_'+phase
        assert gp.PHASE_LABELS[phase] in format_mem_panel(snap)
        assert mon._memory_generation == 1
    finally:
        mon.close()


def test_window_resolution_waits_and_binds_new_window_without_old_fallback(monkeypatch):
    from mm_assist.jobs.state_watch import resolve_game_window
    from mm_assist.platform import window
    bound = []
    current = [None, NS(hwnd=44), NS(hwnd=55)]
    monkeypatch.setattr(window, 'find_window', lambda title: current.pop(0))
    monkeypatch.setattr(window, '_hwnd_exe_basename', lambda hwnd: 'other.exe' if hwnd == 44 else 'MabinogiMobile.exe')
    monkeypatch.setattr(process, 'bind_game_window', bound.append)
    cfg = NS(window=NS(title_substr='瑪奇'))
    assert resolve_game_window(cfg) is None
    assert resolve_game_window(cfg) is None
    assert resolve_game_window(cfg).hwnd == 55
    assert bound == [0,0,55]


def test_watch_command_starts_without_game_window(monkeypatch):
    from mm_assist import cli
    from mm_assist.jobs import state_watch
    calls = []
    monkeypatch.setattr(cli, 'assert_protocol_ready', lambda: None)
    monkeypatch.setattr(cli, '_require_window', lambda cfg: pytest.fail('watch must wait'))
    monkeypatch.setattr(state_watch, 'resolve_game_window', lambda cfg: None)
    monkeypatch.setattr(state_watch, 'run_state_watch', lambda cfg,w,**k: calls.append(w) or 0)
    assert cli.cmd_watch(NS()) == 0 and calls == [None]


@pytest.mark.parametrize('phase', ['title','character_select','waiting_process','loading','in_game'])
def test_life_pump_waits_before_dialog_skip_or_recovery(monkeypatch, phase):
    from mm_assist.jobs import state_watch
    from mm_assist.life_plan import bar_ui, controller
    from mm_assist.life_execute import repair_dialog, ui_act
    messages = []
    state = NS(running=True,current=NS(id='current',kind='claim'),life_started_at=5)
    monkeypatch.setattr(state_watch, 'load_watch_ready', lambda: dict(pid=os.getpid(),game_phase=phase))
    monkeypatch.setattr(controller, 'select_ready_current', lambda: state)
    monkeypatch.setattr(controller, 'get_controller', lambda: NS(running=False,current=None))
    monkeypatch.setattr(controller, 'set_current_action', lambda msg,**k: messages.append(msg))
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    reached = []
    monkeypatch.setattr(repair_dialog, 'handle_life_dialog_skip', lambda *a: reached.append(True) or True)
    bar_ui.pump_life_once.__wrapped__.__wrapped__(NS(), NS(hwnd=1))
    assert bool(reached) == (phase == 'in_game')
    assert messages == ([] if phase == 'in_game' else [gp.PHASE_LABELS[phase]])


@pytest.mark.parametrize('cancel', [False, True])
def test_prepare_waits_for_game_and_respects_cancellation(monkeypatch, cancel):
    from mm_assist.life_plan import bar_ui, controller
    state = NS(preparing=False, paused=False, prepare_token=42, running=False)
    waiting = iter(['标题页面', '标题页面' if cancel else ''])
    snapshots = []
    monkeypatch.setattr(bar_ui, '_PUMP', None)
    monkeypatch.setattr(bar_ui, '_watch_game_wait', lambda: next(waiting))
    monkeypatch.setattr(bar_ui.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(controller, 'get_controller', lambda: state)
    def mark(**kwargs):
        state.preparing = True
        return 42,state
    monkeypatch.setattr(controller, 'mark_life_preparing', mark)
    monkeypatch.setattr(controller, 'apply_prepared_snapshot', lambda *a: NS(running=False,current_action='done'))
    def hint(message):
        if cancel and message == '标题页面':
            state.preparing = False
    def snapshot(**kwargs):
        snapshots.append(True)
        return object()
    assert bar_ui.start_life_prepare(None,None,snapshot_fn=snapshot,on_hint=hint)
    worker = bar_ui._PUMP
    if worker is not None:
        worker.join(2)
        assert not worker.is_alive()
    assert snapshots == ([] if cancel else [True])
