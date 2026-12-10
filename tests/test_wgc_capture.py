from concurrent.futures import Future
from dataclasses import replace
import gc
import sys
import threading
import time
import weakref
from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.platform import capture, wgc
from mm_assist.platform.window import WindowInfo


@pytest.fixture
def native(monkeypatch):
    state = NS(win=WindowInfo(7, 'game', 12, 22, 4, 3), bounds=(10, 20, 18, 28), pid=13,
               alive=True, exists=True, visible=True, iconic=False, start_error=False,
               stop_error=False, finished=False, events=[], options=[], workers=[], engines=[])
    def stop():
        state.events.append('stop')
        if state.stop_error:
            raise RuntimeError('stop failed')
        state.finished = True
    class Engine:
        def __init__(self, **options):
            state.options.append(options)
            state.engines.append(self)
            self.capture = object()
        def start_free_threaded(self):
            if state.start_error:
                raise RuntimeError('start failed')
            return NS(stop=stop, is_finished=lambda: state.finished)
    monkeypatch.setitem(sys.modules, 'windows_capture', NS(WindowsCapture=Engine))
    monkeypatch.setattr(wgc.ctypes, 'windll', NS(user32=NS(IsWindow=lambda _: state.exists,
        IsWindowVisible=lambda _: state.visible, IsIconic=lambda _: state.iconic)))
    monkeypatch.setattr(wgc, '_bounds', lambda _: state.bounds)
    monkeypatch.setattr(wgc, 'refresh_window', lambda _: state.win)
    monkeypatch.setattr(wgc.process, 'pid_from_hwnd', lambda _: state.pid)
    monkeypatch.setattr(wgc.process, 'open_process', lambda _: state.events.append('open') or 1000)
    monkeypatch.setattr(wgc.process, 'process_birth', lambda _: 17)
    monkeypatch.setattr(wgc.process, 'process_handle_alive', lambda _: state.alive)
    monkeypatch.setattr(wgc.process, 'close_handle', lambda _: state.events.append('handle'))
    yield state
    for worker in state.workers:
        worker.join(1)
        assert not worker.is_alive()


def request(session, native, monkeypatch, timeout=.1):
    ready = threading.Event()
    original = session._condition.wait
    def wait(seconds):
        ready.set()
        return original(seconds)
    monkeypatch.setattr(session._condition, 'wait', wait)
    future = Future()
    def run():
        try:
            future.set_result(session.grab(timeout))
        except BaseException as exc:
            future.set_exception(exc)
    worker = threading.Thread(target=run)
    native.workers.append(worker)
    worker.start()
    assert ready.wait(.5)
    return future


def frame(session):
    raw = np.arange(256, dtype=np.uint8).reshape(8, 8, 4)
    return NS(width=8, height=8, frame_buffer=raw,
              timespan=max(int(time.perf_counter() * 10000000), session._last_ticks + 1))


def test_native_new_frame_owns_cropped_bgr_and_repeated_requests_are_independent(native, monkeypatch):
    session = wgc.WgcCapture(native.win)
    try:
        first = request(session, native, monkeypatch)
        source = frame(session)
        session._frame(source, None)
        image = first.result(.5)
        assert native.options == [{'cursor_capture': False, 'draw_border': True, 'window_hwnd': 7}]
        assert image.shape == (3, 4, 3) and image[0, 0].tolist() == [72, 73, 74]
        assert image.dtype == np.uint8 and image.flags.owndata and image.flags.c_contiguous
        assert session.metadata['pid'] == 13 and session.metadata['birth'] == 17
        assert session.metadata['arrived_qpc'] >= session.metadata['requested_qpc']
        source.frame_buffer[:] = 0
        assert image[0, 0].tolist() == [72, 73, 74]
        second = request(session, native, monkeypatch)
        session._frame(frame(session), None)
        assert np.array_equal(image, second.result(.5)) and not np.shares_memory(image, second.result())
    finally:
        session.close()
        session.close()
    assert native.events == ['open', 'stop', 'handle']


@pytest.mark.parametrize('when', ['before', 'after'])
@pytest.mark.parametrize('change', ['pid', 'dead', 'missing', 'hidden', 'iconic', 'client', 'bounds'])
def test_window_and_bound_process_must_match_on_both_sides(native, monkeypatch, when, change):
    session = wgc.WgcCapture(native.win)
    def mutate():
        if change == 'pid': native.pid += 1
        elif change == 'dead': native.alive = False
        elif change == 'missing': native.exists = False
        elif change == 'hidden': native.visible = False
        elif change == 'iconic': native.iconic = True
        elif change == 'client': native.win = replace(native.win, left=native.win.left + 1)
        else: native.bounds = (11, 20, 19, 28)
    try:
        if when == 'before':
            mutate()
            with pytest.raises(capture.CaptureUnavailable, match='target changed'):
                session.grab()
        else:
            pending = request(session, native, monkeypatch)
            mutate()
            session._frame(frame(session), None)
            with pytest.raises(capture.CaptureUnavailable, match='target changed'):
                pending.result(.5)
    finally:
        session.close()
    assert native.events[-1] == 'handle'


@pytest.mark.parametrize('fault', ['dimensions', 'channels', 'dtype', 'crop', 'stale', 'future',
                                  'duplicate', 'out_of_order', 'black', 'zero_ticks', 'noninteger_ticks',
                                  'conversion_error', 'before_request'])
def test_invalid_or_repeated_native_frames_cannot_satisfy_a_new_request(native, monkeypatch, fault):
    if fault == 'crop': native.bounds = (15, 25, 23, 33)
    session = wgc.WgcCapture(native.win)
    try:
        if fault in {'duplicate', 'out_of_order'}:
            seed = request(session, native, monkeypatch)
            session._frame(frame(session), None)
            assert seed.result(.5).shape == (3, 4, 3)
        pending = request(session, native, monkeypatch, timeout=.02)
        bad = frame(session)
        if fault == 'dimensions': bad.width += 1
        elif fault == 'channels': bad.frame_buffer = bad.frame_buffer[:, :, :3]
        elif fault == 'dtype': bad.frame_buffer = bad.frame_buffer.astype(float)
        elif fault == 'stale': bad.timespan -= 10000000
        elif fault == 'future': bad.timespan += 10000000
        elif fault == 'duplicate': bad.timespan = session._last_ticks
        elif fault == 'out_of_order': bad.timespan = session._last_ticks - 1
        elif fault == 'black': bad.frame_buffer[:] = 0
        elif fault == 'zero_ticks': bad.timespan = 0
        elif fault == 'noninteger_ticks': bad.timespan = float('nan')
        elif fault == 'before_request': bad.timespan = int((session._requested_at - .01) * 10000000)
        elif fault == 'conversion_error':
            def fail(*args): raise ValueError('conversion failed')
            monkeypatch.setattr(wgc.cv2, 'cvtColor', fail)
        session._frame(bad, None)
        with pytest.raises(capture.CaptureUnavailable, match='current frame unavailable'):
            pending.result(.5)
        assert not session._wanted
    finally:
        session.close()


def test_frame_that_expires_after_notification_is_not_returned(native, monkeypatch):
    session = wgc.WgcCapture(native.win)
    clock = [100.]
    monkeypatch.setattr(wgc, 'time', NS(perf_counter=lambda: clock[0]))
    check = session._check_target
    calls = []
    def current():
        check()
        calls.append(True)
        if len(calls) == 2: clock[0] += 1.
    monkeypatch.setattr(session, '_check_target', current)
    try:
        waiting = request(session, native, monkeypatch)
        fresh = frame(session)
        fresh.timespan = 1000000000
        session._frame(fresh, None)
        with pytest.raises(capture.CaptureUnavailable, match='frame expired'):
            waiting.result(.5)
    finally:
        session.close()


def test_timed_out_conversion_cannot_publish_into_the_next_request(native, monkeypatch):
    session = wgc.WgcCapture(native.win)
    entered, release = threading.Event(), threading.Event()
    original = wgc.cv2.cvtColor
    def convert(*args):
        entered.set()
        assert release.wait(.5)
        return original(*args)
    monkeypatch.setattr(wgc.cv2, 'cvtColor', convert)
    try:
        expired = request(session, native, monkeypatch, timeout=.02)
        worker = threading.Thread(target=session._frame, args=(frame(session), None))
        native.workers.append(worker)
        worker.start()
        assert entered.wait(.5)
        with pytest.raises(capture.CaptureUnavailable): expired.result(.5)
        current = request(session, native, monkeypatch, timeout=.2)
        release.set()
        worker.join(.5)
        assert not current.done() and session._wanted and session._published == 0
        session._frame(frame(session), None)
        assert current.result(.5).shape == (3, 4, 3)
    finally:
        release.set()
        session.close()


@pytest.mark.parametrize('failure', ['none', 'start', 'stop'])
def test_session_close_wakes_waiters_and_releases_its_process_handle(native, monkeypatch, failure):
    if failure == 'start':
        native.start_error = True
        with pytest.raises(RuntimeError, match='start failed'): wgc.WgcCapture(native.win)
        assert native.events == ['open', 'handle']
        return
    session = wgc.WgcCapture(native.win)
    waiting = request(session, native, monkeypatch)
    native.stop_error = failure == 'stop'
    if native.stop_error:
        with pytest.raises(RuntimeError, match='stop failed'): session.close()
    else: session.close()
    with pytest.raises(capture.CaptureUnavailable): waiting.result(.5)
    session.close()
    assert session._handle is None and session._control is None
    assert native.events == ['open', 'stop', 'handle']


@pytest.mark.parametrize('mode', ['wgc', 'missing', 'timeout', 'close_error', 'resize',
                                 'mss', 'bitblt', 'printwindow'])
def test_auto_capture_reuses_fresh_renderer_and_explicit_backends_stay_explicit(monkeypatch, mode):
    fresh = np.full((3, 4, 3), 80, np.uint8)
    rendered = np.full((3, 4, 3), 100, np.uint8)
    events = []
    class Session:
        def __init__(self, win):
            events.append('start')
            if mode == 'missing': raise ModuleNotFoundError('optional backend')
            self.win = win
        def matches(self, win): return win == self.win
        def grab(self):
            events.append('grab')
            if mode in {'timeout', 'close_error'}: raise capture.CaptureUnavailable('no fresh frame')
            return fresh
        def close(self):
            events.append('stop')
            if mode == 'close_error': raise RuntimeError('stop failed')
    monkeypatch.setattr(wgc, 'WgcCapture', Session)
    monkeypatch.setattr(capture, 'mss', lambda: NS(close=lambda: None))
    monkeypatch.setattr(capture, 'time', NS(perf_counter=lambda: 10.))
    grabber = capture.Grabber(mode if mode in {'mss', 'bitblt', 'printwindow'} else 'auto')
    monkeypatch.setattr(grabber, '_printwindow_client', lambda _: events.append('printwindow') or rendered)
    monkeypatch.setattr(grabber, '_bitblt_client', lambda _: events.append('bitblt') or rendered)
    monkeypatch.setattr(grabber, 'grab_rect', lambda *a: events.append('mss') or rendered)
    win = WindowInfo(7, 'game', 12, 22, 4, 3)
    try:
        first = grabber.grab_client(win)
        second = grabber.grab_client(replace(win, width=5) if mode == 'resize' else win)
        if mode in {'wgc', 'resize'}:
            assert first is fresh and second is fresh and grabber._last_source == 'wgc'
            assert events.count('start') == (2 if mode == 'resize' else 1)
            assert events.count('grab') == 2
        elif mode in {'missing', 'timeout', 'close_error'}:
            assert first is rendered and second is rendered and grabber._last_source == 'printwindow'
            assert events.count('start') == 1 and events.count('printwindow') == 2
            if mode == 'close_error': assert grabber._wgc_retry_at == float('inf')
        else:
            assert first is rendered and second is rendered and events == [mode, mode]
    finally:
        grabber.close()


@pytest.mark.parametrize('entries', [('get', 'get'), ('get', 'configure'), ('configure', 'get')])
def test_shared_capture_factory_cannot_orphan_a_second_live_capture(monkeypatch, entries):
    entered, attempted, release = threading.Event(), threading.Event(), threading.Event()
    lock = threading.RLock()
    created, closed, results = [], [], []
    class FactoryLock:
        def __enter__(self):
            if threading.current_thread().name == 'second': attempted.set()
            lock.acquire()
        def __exit__(self, *args): lock.release()
    class Backend:
        def __init__(self, method='auto'):
            created.append(self)
            if threading.current_thread().name == 'second': attempted.set()
            entered.set()
            assert release.wait(1)
        def close(self): closed.append(self)
    monkeypatch.setattr(capture, '_default', None)
    monkeypatch.setattr(capture, '_default_method', 'auto')
    monkeypatch.setattr(capture, '_default_lock', FactoryLock(), raising=False)
    monkeypatch.setattr(capture, 'Grabber', Backend)
    def get(entry):
        results.append(capture.get_grabber() if entry == 'get' else capture.configure_grabber('auto'))
    first = threading.Thread(target=get, args=(entries[0],), name='first')
    second = threading.Thread(target=get, args=(entries[1],), name='second')
    try:
        first.start()
        assert entered.wait(.5)
        second.start()
        assert attempted.wait(.5)
    finally:
        release.set()
        first.join(1)
        if second.ident is not None: second.join(1)
    assert not first.is_alive() and not second.is_alive()
    assert len(created) == 1 and len(results) == 2 and results[0] is results[1] is capture._default
    old = capture._default
    assert capture.configure_grabber('printwindow') is not old
    assert len(created) == 2 and closed == [old]


def test_closed_capture_drops_callback_cycles_even_if_native_wrapper_is_retained(native):
    session = wgc.WgcCapture(native.win)
    session._image = np.full((3, 4, 3), 80, np.uint8)
    owner, pixels = weakref.ref(session), weakref.ref(session._image)
    engine = native.engines[0]
    session.close()
    del session
    gc.collect()
    assert owner() is None and pixels() is None
    assert engine.capture is None
    late = []
    engine.frame_handler(None, NS(stop=lambda: late.append('stop')))
    engine.closed_handler()
    assert late == ['stop']
