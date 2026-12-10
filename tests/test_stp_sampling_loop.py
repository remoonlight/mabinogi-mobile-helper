import threading
from types import SimpleNamespace

import pytest

from mm_assist.memory.readers.scene import MemSceneInfo
from mm_assist.perception import scene
from test_stp_current_state import monitor, native_fact, STOP_IDENTITY


def prepared(monkeypatch):
    mon = monitor(monkeypatch)
    mon._stop_sampler_min_s = .01
    mon._stop_sampler_busy = False
    return mon


def finish(mon):
    close = getattr(mon, '_close_stop_sampler', None)
    if close:
        close()
    worker = getattr(mon, '_stop_sampler_thread', None)
    if worker:
        worker.join(1)
        assert not worker.is_alive()


@pytest.mark.parametrize('value', [False, True])
def test_native_sampler_refreshes_boolean_state_without_main_tick(monkeypatch, value):
    mon = prepared(monkeypatch)
    win = SimpleNamespace(hwnd=123)
    mon._stop_sampler_target = win
    mon._stop_sampler_generation = 1
    mon._stop_mem, mon._stop_mem_last_ts = value, 100.
    event, cycled = threading.Event(), threading.Event()
    cycles, calls = [], []
    def wait(timeout):
        cycles.append(timeout)
        if len(cycles) == 4:cycled.set()
        return event.wait(timeout)
    mon._stop_sampler_wake = SimpleNamespace(clear=event.clear, set=event.set, wait=wait)
    monkeypatch.setattr(mon, '_sample_stop_native_now', lambda w: native_fact(calls.append(w.hwnd) or value))
    try:
        mon._maybe_kick_stop_sampler(win)
        assert cycled.wait(1)
        assert len(calls) >= 4
        assert mon._params_line(MemSceneInfo(ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))) == f'stp={int(value)}'
    finally:
        finish(mon)


@pytest.mark.parametrize('case', ['unknown', 'expired', 'future', 'near_expiry', 'non_boolean'])
def test_native_sampler_replaces_unknown_or_expiring_state(monkeypatch, case):
    mon = prepared(monkeypatch)
    win = SimpleNamespace(hwnd=123)
    mon._stop_sampler_target = win
    mon._stop_sampler_generation = 1
    mon.last_ms = SimpleNamespace(ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    mon._stop_mem, mon._stop_mem_last_ts = None, 0.
    mon._stop_mem = None if case == 'unknown' else 0 if case == 'non_boolean' else False
    mon._stop_mem_last_ts = (97. if case == 'expired' else 101. if case == 'future'
                            else 100.-scene.STOP_SAMPLE_MAX_AGE_S+mon._stop_sampler_min_s/2)
    applied = threading.Event()
    original = mon._apply_stop_sample
    def apply(*a, **k):
        original(*a, **k)
        applied.set()
    monkeypatch.setattr(mon, '_sample_stop_native_now', lambda w: native_fact(True))
    monkeypatch.setattr(mon, '_apply_stop_sample', apply)
    try:
        mon._maybe_kick_stop_sampler(win)
        assert applied.wait(1)
        assert mon.read_stop_sample() == {'stp': 1, 'timestamp': 100., 'generation': mon._stop_sampler_generation}
    finally:
        finish(mon)


def test_changed_window_invalidates_fresh_memory_before_sampling(monkeypatch):
    mon = prepared(monkeypatch)
    mon._stop_sampler_target = SimpleNamespace(hwnd=123)
    mon._stop_sampler_generation = 1
    mon._stop_mem, mon._stop_mem_last_ts = False, 100.
    mon.last_ms = SimpleNamespace(ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))
    event, waiting, applied = threading.Event(), threading.Event(), threading.Event()
    def wait(timeout):
        waiting.set()
        return event.wait(timeout)
    mon._stop_sampler_wake = SimpleNamespace(clear=event.clear, set=event.set, wait=wait)
    calls = []
    original = mon._apply_stop_sample
    def apply(*a, **k):
        original(*a, **k)
        applied.set()
    def sample(w):
        if w.hwnd == 456:
            assert mon.read_stop_sample()['stp'] is None
        calls.append(w.hwnd)
        return native_fact(True)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    monkeypatch.setattr(mon, '_apply_stop_sample', apply)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert waiting.wait(1) and calls == [123]
        worker = mon._stop_sampler_thread
        applied.clear()
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=456))
        assert applied.wait(1)
        assert mon._stop_sampler_thread is worker and set(calls) == {123, 456}
        assert mon.read_stop_sample() == {'stp': 1, 'timestamp': 100., 'generation': 2}
    finally:
        finish(mon)


def test_slow_main_tick_does_not_stop_native_sample_refresh(monkeypatch):
    mon = prepared(monkeypatch)
    two = threading.Event()
    calls = []
    def sample(win):
        calls.append(win.hwnd)
        if len(calls) == 2:
            monkeypatch.setattr(scene.time, 'time', lambda: 104.)
            two.set()
        return native_fact(True)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert two.wait(.5), 'Pixel refresh depended on another main tick'


        done = threading.Event()
        original = mon._apply_stop_sample
        def apply(*args, **kwargs):
            original(*args, **kwargs)
            if mon._stop_mem_last_ts == 104.:
                done.set()
        monkeypatch.setattr(mon, '_apply_stop_sample', apply)
        assert done.wait(.5)
        assert mon._params_line(MemSceneInfo(ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))) == 'stp=1'
    finally:
        finish(mon)


def test_repeated_tick_keeps_one_native_sampling_worker(monkeypatch):
    mon = prepared(monkeypatch)
    entered, release = threading.Event(), threading.Event()
    calls = []
    def sample(win):
        calls.append(win.hwnd)
        entered.set()
        release.wait(1)
        return native_fact(True)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert entered.wait(.5)
        worker = getattr(mon, '_stop_sampler_thread', None)
        for _ in range(5):
            mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert len(calls) == 1
        assert worker is not None and mon._stop_sampler_thread is worker
    finally:
        release.set()
        finish(mon)


def test_changed_target_discards_old_inflight_sample(monkeypatch):
    mon = prepared(monkeypatch)
    entered, release, current = threading.Event(), threading.Event(), threading.Event()
    def sample(win):
        if win.hwnd == 123:
            entered.set()
            release.wait(1)
            return native_fact(True)
        current.set()
        return native_fact(False)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert entered.wait(.5)
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=456))
        release.set()
        assert current.wait(.5)
        finish(mon)
        assert mon._stop_mem is not True
    finally:
        release.set()
        finish(mon)


def test_missing_window_pauses_sampling_and_clears_old_fact(monkeypatch):
    mon = prepared(monkeypatch)
    entered, release = threading.Event(), threading.Event()
    def sample(win):
        entered.set()
        release.wait(1)
        return native_fact(True)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert entered.wait(.5)
        mon._maybe_kick_stop_sampler(None)
        release.set()
        finish(mon)
        assert mon._stop_mem is None
        assert mon._params_line(MemSceneInfo(ui_stack_ready=True, memory_process=dict(STOP_IDENTITY))) == 'stp=?'
    finally:
        release.set()
        finish(mon)


def test_native_read_exception_does_not_strand_the_sampler(monkeypatch):
    mon = prepared(monkeypatch)
    recovered = threading.Event()
    calls = []
    def sample(win):
        calls.append(win.hwnd)
        if len(calls) == 1:
            raise RuntimeError('transient capture failure')
        recovered.set()
        return native_fact(False)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert recovered.wait(.5)
    finally:
        finish(mon)


def test_close_rejects_late_result_and_cannot_start_another_worker(monkeypatch):
    mon = prepared(monkeypatch)
    entered, release = threading.Event(), threading.Event()
    def sample(win):
        entered.set()
        release.wait(1)
        return native_fact(True)
    monkeypatch.setattr(mon, '_sample_stop_native_now', sample)
    try:
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert entered.wait(.5)
        close = getattr(mon, '_close_stop_sampler', None)
        assert close is not None
        close()
        release.set()
        finish(mon)
        assert mon._stop_mem is None
        mon._maybe_kick_stop_sampler(SimpleNamespace(hwnd=123))
        assert not mon._stop_sampler_busy
    finally:
        release.set()
        finish(mon)


@pytest.mark.parametrize('fault', ['none', 'pid_changed', 'resized', 'wrong_process', 'stable'])
def test_native_sample_checks_window_association_before_adoption(monkeypatch, fault):
    mon = prepared(monkeypatch)
    win = SimpleNamespace(hwnd=123, left=0, top=0, width=320, height=240)
    windows = iter([win, SimpleNamespace(**{**vars(win), 'width': 321}) if fault == 'resized' else win])
    pids = iter([None if fault == 'none' else 101, 102 if fault == 'pid_changed' else 101])
    monkeypatch.setattr('mm_assist.platform.window.refresh_window', lambda w: next(windows))
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd', lambda hwnd: next(pids))
    fact = native_fact(False)
    if fault == 'wrong_process':
        fact['game_pid'] = 102
    mon._action_reader = SimpleNamespace(read_stop_state=lambda **kw: fact)
    result = mon._sample_stop_native_now(win)
    assert result is (fact if fault == 'stable' else None)
