import ctypes
from ctypes import wintypes
import threading
import time

import cv2
import numpy as np

from mm_assist.memory import process
from mm_assist.platform.capture import CaptureUnavailable, _looks_black
from mm_assist.platform.window import refresh_window


def _window_key(win):
    return win.hwnd, win.left, win.top, win.width, win.height


def _bounds(hwnd):
    rect = wintypes.RECT()
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(rect), ctypes.sizeof(rect)):
        raise CaptureUnavailable('WGC window bounds unavailable')
    return rect.left, rect.top, rect.right, rect.bottom


def _stop_capture_frame(frame, control):
    control.stop()


class WgcCapture:
    def __init__(self, win):
        from windows_capture import WindowsCapture

        self.win = win
        self._condition = threading.Condition()
        self._serial = threading.Lock()
        self._closed = False
        self._generation = self._published = self._last_ticks = 0
        self._requested_at = 0.
        self._wanted = False
        self._image = self.metadata = None
        self._handle = self._control = None
        self._pid = process.pid_from_hwnd(win.hwnd)
        if not self._pid:
            raise CaptureUnavailable('WGC window process unavailable')
        try:
            self._handle = process.open_process(self._pid)
            self._birth = process.process_birth(self._handle)
            self._bounds = _bounds(win.hwnd)
            self._check_target()
            self._capture = WindowsCapture(cursor_capture=False, draw_border=True, window_hwnd=win.hwnd)
            self._capture.frame_handler = self._frame
            self._capture.closed_handler = self._on_closed
            self._control = self._capture.start_free_threaded()
        except BaseException:
            self.close()
            raise

    def matches(self, win):
        return _window_key(win) == _window_key(self.win)

    def _check_target(self):
        win = self.win
        user = ctypes.windll.user32
        if (self._closed or not self._handle or not process.process_handle_alive(self._handle)
                or process.pid_from_hwnd(win.hwnd) != self._pid
                or not user.IsWindow(win.hwnd) or not user.IsWindowVisible(win.hwnd)
                or user.IsIconic(win.hwnd) or not self.matches(refresh_window(win))
                or _bounds(win.hwnd) != self._bounds):
            raise CaptureUnavailable('WGC target changed')

    def _frame(self, frame, control):
        arrived = time.perf_counter()
        with self._condition:
            if self._closed or not self._wanted or arrived < self._requested_at:
                return
            generation = self._generation
            requested_at = self._requested_at
        try:
            win = self.win
            left, top, right, bottom = self._bounds
            x, y = win.left - left, win.top - top
            ticks = frame.timespan
            raw = frame.frame_buffer
            if (type(ticks) is not int or ticks <= self._last_ticks
                    or not -.05 <= arrived - ticks / 10000000 <= .25
                    or ticks / 10000000 < requested_at
                    or (frame.width, frame.height) != (right - left, bottom - top)
                    or raw.shape != (frame.height, frame.width, 4) or raw.dtype != np.uint8
                    or not 0 <= x < x + win.width <= frame.width
                    or not 0 <= y < y + win.height <= frame.height):
                return
            image = cv2.cvtColor(raw[y:y + win.height, x:x + win.width], cv2.COLOR_BGRA2BGR)
            if not image.flags.owndata or not image.flags.c_contiguous or _looks_black(image):
                return
            with self._condition:
                if (self._closed or not self._wanted or self._generation != generation
                        or ticks <= self._last_ticks):
                    return
                self._last_ticks = ticks
                self._image = image
                self.metadata = {'requested_qpc': self._requested_at, 'arrived_qpc': arrived,
                                 'render_ticks_100ns': ticks, 'pid': self._pid, 'birth': self._birth}
                self._published = generation
                self._wanted = False
                self._condition.notify_all()
        except Exception:
            return

    def _on_closed(self):
        with self._condition:
            self._closed = True
            self._wanted = False
            self._condition.notify_all()

    def grab(self, timeout=.5):
        with self._serial:
            self._check_target()
            with self._condition:
                if self._closed:
                    raise CaptureUnavailable('WGC capture closed')
                self._generation += 1
                generation = self._generation
                self._requested_at = time.perf_counter()
                self._wanted = True
                ready = self._condition.wait_for(lambda: self._published == generation or self._closed, timeout)
                if not ready or self._closed:
                    self._wanted = False
                    raise CaptureUnavailable('WGC current frame unavailable')
                image, metadata = self._image, self.metadata
            self._check_target()
            if not -.05 <= time.perf_counter() - metadata['render_ticks_100ns'] / 10000000 <= .25:
                raise CaptureUnavailable('WGC frame expired')
            return image

    def close(self):
        with self._condition:
            self._closed = True
            self._wanted = False
            self._condition.notify_all()
            control, self._control = self._control, None
            handle, self._handle = self._handle, None
            capture, self._capture = getattr(self, '_capture', None), None
        try:
            if control is not None and not control.is_finished():
                control.stop()
        finally:
            try:
                if capture is not None:
                    capture.frame_handler = _stop_capture_frame
                    capture.closed_handler = lambda: None
                    capture.capture = None
            finally:
                self._image = None
                if handle:
                    process.close_handle(handle)
