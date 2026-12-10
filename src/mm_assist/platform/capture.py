from __future__ import annotations

import logging
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from mss import mss

from mm_assist.platform.window import WindowInfo, restore_no_activate

log = logging.getLogger(__name__)

_PW_RENDERFULLCONTENT = 0x00000002
_SRCCOPY = 0x00CC0020


class CaptureUnavailable(RuntimeError):
    pass


class Grabber:

    def __init__(self, method: str = "auto") -> None:
        self.method = (method or "auto").lower()
        self._sct = mss()
        self._last_source: str | None = None
        self._wgc = None
        self._wgc_lock = threading.RLock()
        self._wgc_retry_at = 0.

    def close(self) -> None:
        try:
            self._sct.close()
        except Exception:
            pass
        with self._wgc_lock:
            self._close_wgc()

    def _close_wgc(self):
        session, self._wgc = self._wgc, None
        if session is not None:
            try:
                session.close()
            except Exception:
                self._wgc_retry_at = float('inf')
                log.debug('WGC capture cleanup failed', exc_info=True)

    def grab_rect(self, left: int, top: int, width: int, height: int) -> np.ndarray:
        mon = {"left": int(left), "top": int(top), "width": int(width), "height": int(height)}
        shot = self._sct.grab(mon)
        return cv2.cvtColor(np.asarray(shot, dtype=np.uint8),cv2.COLOR_BGRA2BGR)

    def grab_client(self, win: WindowInfo) -> np.ndarray:
        method = self.method
        if method == "mss":
            img = self.grab_rect(win.left, win.top, win.width, win.height)
            self._note("mss")
            return img
        if method == "printwindow":
            img = self._printwindow_client(win)
            if img is None:
                raise CaptureUnavailable("PrintWindow 失败（窗口可能最小化或被保护）")
            self._note("printwindow")
            return img
        if method == "bitblt":
            img = self._bitblt_client(win)
            if img is None or _looks_black(img):
                raise CaptureUnavailable("BitBlt 失败或黑屏")
            self._note("bitblt")
            return img


        return self._rendered_client(win)

    def _rendered_client(self, win: WindowInfo) -> np.ndarray:
        image = self._wgc_client(win)
        if image is not None:
            self._note('wgc')
            return image
        image = self._printwindow_client(win)
        if image is None or _looks_black(image):
            raise CaptureUnavailable('PrintWindow 失败或黑屏，不能使用可能过期的客户区表面')
        self._note('printwindow')
        return image


    def _wgc_client(self, win):
        if sys.platform != 'win32':
            return None
        with self._wgc_lock:
            if time.perf_counter() < self._wgc_retry_at:
                return None
            try:
                from mm_assist.platform.wgc import WgcCapture
                if self._wgc is not None and not self._wgc.matches(win):
                    self._close_wgc()
                    if self._wgc_retry_at == float('inf'):
                        return None
                if self._wgc is None:
                    self._wgc = WgcCapture(win)
                return self._wgc.grab()
            except Exception as exc:
                self._wgc_retry_at = time.perf_counter() + 1.
                self._close_wgc()
                log.debug('WGC capture unavailable: %s', exc)
                return None


    def _note(self, source: str) -> None:
        if self._last_source != source:
            self._last_source = source
            log.info("capture source=%s method=%s", source, self.method)

    def _printwindow_client(self, win: WindowInfo) -> np.ndarray | None:
        if sys.platform != "win32":
            return None
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = int(win.hwnd)


        try:
            if user32.IsIconic(hwnd):
                restore_no_activate(hwnd)
        except Exception:
            pass

        wr = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(wr)):
            return None
        win_left, win_top = int(wr.left), int(wr.top)
        win_w = int(wr.right - wr.left)
        win_h = int(wr.bottom - wr.top)
        if win_w <= 0 or win_h <= 0:
            return None

        rgba=_gdi_capture(hwnd,win_w,win_h,
            lambda user,gdi,src,dst:user.PrintWindow(hwnd,dst,_PW_RENDERFULLCONTENT)==1
            or user.PrintWindow(hwnd,dst,0)==1,window_dc=True)
        if rgba is None:return None

        ox = int(win.left - win_left)
        oy = int(win.top - win_top)
        x1 = min(win_w, ox + win.width)
        y1 = min(win_h, oy + win.height)
        x0 = max(0, ox)
        y0 = max(0, oy)
        if x1 <= x0 or y1 <= y0:
            return None
        return cv2.cvtColor(rgba[y0:y1, x0:x1],cv2.COLOR_BGRA2BGR)

    def _bitblt_client(self, win: WindowInfo) -> np.ndarray | None:
        if sys.platform != "win32":return None
        width,height=int(win.width),int(win.height)
        if width<=0 or height<=0:return None
        hwnd=int(win.hwnd)
        rgba=_gdi_capture(hwnd,width,height,
            lambda user,gdi,src,dst:gdi.BitBlt(dst,0,0,width,height,src,0,0,_SRCCOPY))
        return cv2.cvtColor(rgba,cv2.COLOR_BGRA2BGR) if rgba is not None else None


def _gdi_capture(hwnd,width,height,draw,*,window_dc=False):
    import ctypes
    from ctypes import wintypes as w
    user,gdi=ctypes.windll.user32,ctypes.windll.gdi32
    source=(user.GetWindowDC if window_dc else user.GetDC)(hwnd)
    if not source:return None
    dc=bitmap=previous=0
    try:
        dc=gdi.CreateCompatibleDC(source)
        if not dc:return None
        bitmap=gdi.CreateCompatibleBitmap(source,width,height)
        if not bitmap:return None
        previous=gdi.SelectObject(dc,bitmap)
        if previous in (0,-1):return None
        if not draw(user,gdi,source,dc):return None
        gdi.SelectObject(dc,previous);previous=0
        class Header(ctypes.Structure):
            _fields_=[
                ('size',w.DWORD),
                ('width',w.LONG),
                ('height',w.LONG),
                ('planes',w.WORD),
                ('bits',w.WORD),
                ('compression',w.DWORD),
                ('image_size',w.DWORD),
                ('xppm',w.LONG),
                ('yppm',w.LONG),
                ('colors',w.DWORD),
                ('important',w.DWORD)]
        class Info(ctypes.Structure):
            _fields_=[('header',Header),('colors',w.DWORD*3)]
        info=Info();info.header=Header(ctypes.sizeof(Header),width,-height,1,32,0,0,0,0,0,0)
        buffer=(ctypes.c_ubyte*(width*height*4))()
        copied=gdi.GetDIBits(dc,bitmap,0,height,ctypes.byref(buffer),ctypes.byref(info),0)
        return np.frombuffer(buffer,dtype=np.uint8).reshape(height,width,4) if copied==height else None
    finally:
        if previous not in (0,-1):gdi.SelectObject(dc,previous)
        if bitmap:gdi.DeleteObject(bitmap)
        if dc:gdi.DeleteDC(dc)
        user.ReleaseDC(hwnd,source)


def _looks_black(img):
    if img is None or img.size==0:
        return True
    mean=(sum(cv2.sumElems(img))/img.size
          if type(img) is np.ndarray and img.dtype==np.uint8 and img.ndim==3 and img.shape[2]==3
          else float(img.mean()))
    return mean<5.0 and float(img.std())<2.0


_default: Grabber | None = None
_default_method: str = "auto"
_default_lock = threading.RLock()


def configure_grabber(method: str = "auto") -> Grabber:
    global _default, _default_method
    with _default_lock:
        if _default is None or _default_method != method:
            if _default is not None:
                _default.close()
            _default = Grabber(method=method)
            _default_method = method
        return _default


def get_grabber() -> Grabber:
    global _default
    with _default_lock:
        if _default is None:
            _default = Grabber()
        return _default


def grab_client(win: WindowInfo, method: str | None = None) -> np.ndarray:
    g = configure_grabber(method) if method else get_grabber()
    if method and g.method != method.lower():
        g = configure_grabber(method)
    return g.grab_client(win)


def save_capture(img_bgr: np.ndarray, out_dir: Path, prefix: str = "cap") -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = out_dir / f"{prefix}_{ts}.png"
    cv2.imwrite(str(path), img_bgr)
    return path
