from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

if sys.platform == "win32":
    import ctypes

    import win32con
    import win32gui
else:  # pragma: no cover
    ctypes = None  # type: ignore
    win32con = None  # type: ignore
    win32gui = None  # type: ignore

log = logging.getLogger(__name__)


_DPI_AWARE_DONE = False
_DPI_AWARE_OK = False


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    left: int
    top: int
    width: int
    height: int


def enable_dpi_aware() -> bool:
    """进程 DPI 感知（幂等）。读客户区前须调用，否则易假半窗。

    返回是否已尝试启用（非 win32 视为无需启用且 ok）。
    """
    global _DPI_AWARE_DONE, _DPI_AWARE_OK
    if _DPI_AWARE_DONE:
        return _DPI_AWARE_OK
    if sys.platform != "win32" or ctypes is None:
        _DPI_AWARE_DONE = True
        _DPI_AWARE_OK = True
        return True
    ok = False
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        ok = True
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            ok = True
        except Exception:

            ok = False
    _DPI_AWARE_DONE = True
    _DPI_AWARE_OK = bool(ok)
    return _DPI_AWARE_OK


def ensure_dpi_aware() -> bool:
    """读窗尺寸前默认入口（幂等）。"""
    if _DPI_AWARE_DONE:
        return _DPI_AWARE_OK
    return enable_dpi_aware()


def _client_geometry(hwnd: int) -> tuple[int, int, int, int] | None:

    ensure_dpi_aware()
    left, top, right, bottom = win32gui.GetClientRect(hwnd)
    w, h = right - left, bottom - top
    if w < 100 or h < 100:
        return None
    pt = win32gui.ClientToScreen(hwnd, (0, 0))
    return pt[0], pt[1], w, h


def find_window(title_substr: str) -> WindowInfo | None:
    ensure_dpi_aware()
    if sys.platform != "win32":
        return None
    found: list[WindowInfo] = []

    def enum_cb(hwnd: int, _: object) -> bool:
        if not win32gui.IsWindowVisible(hwnd):
            return True
        title = win32gui.GetWindowText(hwnd)
        if title_substr not in title:
            return True
        geo = _client_geometry(hwnd)
        if not geo:
            return True
        left, top, w, h = geo
        found.append(WindowInfo(hwnd, title, left, top, w, h))
        return True

    win32gui.EnumWindows(enum_cb, None)
    return found[0] if found else None


def refresh_window(win: WindowInfo) -> WindowInfo:
    """刷新客户区屏幕坐标与尺寸（窗口移动/缩放后必调）。"""
    ensure_dpi_aware()
    if sys.platform != "win32":
        return win
    if not win32gui.IsWindow(win.hwnd):
        return win
    title = win32gui.GetWindowText(win.hwnd) or win.title
    geo = _client_geometry(win.hwnd)
    if not geo:
        return win
    left, top, w, h = geo
    return WindowInfo(win.hwnd, title, left, top, w, h)


def is_foreground(hwnd: int) -> bool:
    if sys.platform != "win32":
        return False
    try:
        return int(win32gui.GetForegroundWindow()) == int(hwnd)
    except Exception:
        return False


def restore_no_activate(hwnd: int) -> None:
    """最小化时恢复显示但不抢前台焦点。"""
    if sys.platform != "win32":
        return
    try:

        win32gui.ShowWindow(hwnd, 4)
    except Exception:
        pass


def _hwnd_exe_basename(hwnd: int) -> str:
    """只读：前台进程映像名（失败→空串；无键鼠）。"""
    if sys.platform != "win32" or ctypes is None or not hwnd:
        return ""
    try:
        pid = ctypes.c_ulong(0)
        ctypes.windll.user32.GetWindowThreadProcessId(int(hwnd), ctypes.byref(pid))
        if not int(pid.value or 0):
            return ""

        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid.value))
        if not h:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(520)
            size = ctypes.c_uint(520)
            ok = ctypes.windll.kernel32.QueryFullProcessImageNameW(
                h, 0, buf, ctypes.byref(size)
            )
            if not ok:
                return ""
            path = str(buf.value or "")
            return path.rsplit("\\", 1)[-1] if path else ""
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    except Exception:
        return ""


_FOCUS_ADVICE_MAX_AGE_S = 10.0


def _advice_age_s(ts: str) -> float | None:
    """FocusWatch 建议的年龄（秒）；无法解析返回 None。"""
    from datetime import datetime, timezone

    t = (ts or "").strip()
    if not t:
        return None
    try:
        if t.endswith("Z"):
            dt = datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromisoformat(t)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - dt).total_seconds()
    except Exception:
        return None


def focus_advice_fail_open_reason(
    adv: dict | None, *, max_age_s: float = _FOCUS_ADVICE_MAX_AGE_S
) -> str:
    """无文件 / ok=false / 超龄 → 原因码并 warning；可采信返回空串。

    不改变 fail-open：调用方仍应放行，只让 focus-watch 失效看得见。
    """
    if not adv or not adv.get("ok"):
        why = "missing" if not adv else "ok_false"
        log.warning("focus_advice_stale（fail-open 放行）：%s", why)
        return why
    age = _advice_age_s(str(adv.get("ts") or ""))
    if age is None:
        log.warning("focus_advice_stale（fail-open 放行）：unparsable_ts")
        return "unparsable_ts"
    if age > float(max_age_s):
        log.warning("focus_advice_stale（fail-open 放行）：stale age=%.1fs", age)
        return "stale"
    return ""


def focus_steal_block_reason(*, max_age_s: float = _FOCUS_ADVICE_MAX_AGE_S) -> str:
    """人在用电脑时该让行：返回拦截原因，空串=放行。

    抢前台会 TOPMOST 闪窗并空按 Alt，人正在打字时被切走极其扰人。FocusWatch
    早就把判据写进 ``logs/focus_watch.json``，但抢焦入口从不读它——本闸门补上。

    只采信**新鲜**建议：watcher 没跑或文件过期即放行，否则离线工具全瘫。
    陈旧/缺文件仍 fail-open，但会 ``focus_advice_stale`` warning，避免挂了看不见。
    LIVE 租约活跃、``in_test_mode`` 放行。agent 心跳**不再**一刀切放行（预打点
    会把长挂让行废掉）；自家 sendinput 与人操作的区分由 FocusWatch
    ``decide_advice(..., agent_hb_age_s=...)`` 比时序写进 advice。
    """
    try:
        from mm_assist.safety.lease import current_lease, in_test_mode

        if in_test_mode():
            return ""
        lease = current_lease()
        if lease is not None and lease.alive():
            return ""
    except Exception:
        pass
    try:
        from mm_assist.jobs.focus_watch import (
            DEFAULT_ADVICE_PATH,
            _abs_log_path,
            read_focus_advice,
        )

        advice_path = _abs_log_path(DEFAULT_ADVICE_PATH)
        adv = read_focus_advice(advice_path)
        if focus_advice_fail_open_reason(adv, max_age_s=max_age_s):
            return ""
        if bool(adv.get("may_steal_focus")) or not bool(adv.get("human_busy")):
            return ""
        return str(adv.get("advice") or "human_busy")
    except Exception as exc:
        log.debug("focus steal gate skip: %s", exc)
        return ""


def focus_window(hwnd: int, *, force: bool = False) -> bool:
    """尽量抢前台；失败时用 AllowSetForeground / TOPMOST / AttachThreadInput / Alt。

    ``force=False`` 时先过 :func:`focus_steal_block_reason`：人在操作电脑就让行，
    返回 False 让调用方走 soft_skip，而不是把人的画面切走。
    """
    if sys.platform != "win32":
        return False
    if not force:
        blocked = focus_steal_block_reason()
        if blocked:
            log.info("focus_window 让行（人在操作）：%s", blocked)
            return False
    user32 = ctypes.windll.user32
    try:

        user32.AllowSetForegroundWindow(-1)
    except Exception:
        pass
    try:
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
    except Exception:
        pass
    try:
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if is_foreground(hwnd):
        return True

    try:
        win32gui.SetWindowPos(
            hwnd,
            win32con.HWND_TOPMOST,
            0,
            0,
            0,
            0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW,
        )
        win32gui.SetWindowPos(
            hwnd,
            win32con.HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_SHOWWINDOW,
        )
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if is_foreground(hwnd):
        return True

    try:
        fg = int(user32.GetForegroundWindow() or 0)
        tid_fg = int(user32.GetWindowThreadProcessId(fg, None)) if fg else 0
        tid_tg = int(user32.GetWindowThreadProcessId(int(hwnd), None))
        if tid_fg and tid_tg and tid_fg != tid_tg:
            user32.AttachThreadInput(tid_fg, tid_tg, True)
            try:
                win32gui.BringWindowToTop(hwnd)
                win32gui.SetForegroundWindow(hwnd)
            finally:
                user32.AttachThreadInput(tid_fg, tid_tg, False)
        else:
            win32gui.BringWindowToTop(hwnd)
            win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    if is_foreground(hwnd):
        return True

    try:
        VK_MENU = 0x12
        KEYUP = 0x0002
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYUP, 0)


        try:
            from mm_assist.jobs.focus_watch import stamp_agent_input_heartbeat

            stamp_agent_input_heartbeat(who="focus_alt_tap")
        except Exception:
            pass
        win32gui.BringWindowToTop(hwnd)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass
    return is_foreground(hwnd)


def bring_to_foreground(
    hwnd: int, *, retries: int = 6, settle_s: float = 0.12, force: bool = False
) -> bool:
    """多次强制前置游戏窗口；返回是否已是前台。

    人在操作电脑时整轮直接让行——否则 retries 次重试会连按多下 Alt、反复闪窗。
    """
    import time

    if sys.platform != "win32":
        return False
    if not force:
        blocked = focus_steal_block_reason()
        if blocked:
            log.info("bring_to_foreground 让行（人在操作）：%s", blocked)
            return False
    for i in range(max(1, int(retries))):
        focus_window(hwnd, force=True)
        time.sleep(settle_s)
        if is_foreground(hwnd):
            return True

        if i % 2 == 1:
            try:
                win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
            except Exception:
                pass
            try:
                ctypes.windll.user32.SwitchToThisWindow(int(hwnd), True)
            except Exception:
                pass
    return is_foreground(hwnd)
