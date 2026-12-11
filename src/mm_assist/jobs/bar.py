"""状态栏常驻测试任务与运行心跳。"""

from __future__ import annotations

from mm_assist.memory.readers.ui_stack import native_sample_age_valid

import ctypes
import json
import logging
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

log = logging.getLogger(__name__)



JOB_STATUSES = frozenset(
    {
        "idle",
        "await_start",
        "await_capture",
        "queued",
        "running",
        "ok",
        "fail",
    }
)
KNOWN_ACTIONS = frozenset(
    {
        "mem_warm_retry",
        "readonly_ui_fine",
        "benchmark_memory",
    }
)

LIVE_ACTIONS = frozenset()

DEFAULT_AUTO_START_S = 0.0


DEFAULT_NEED_UI: dict[str, str] = {
    "mem_warm_retry": "游戏进程在跑即可（只读内存预热，不要求特定 UI）",
    "readonly_ui_fine": (
        "按本次 title 所指画面摆好（只读：粗四位+MainHud icon→细界面；零键鼠）"
    ),
    "benchmark_memory": "游戏在主界面静止（只读内存基准，零键鼠）",
}


HEARTBEAT_MAX_AGE_S = 12.0
_HEARTBEAT_NAME = "state_watch.heartbeat.json"
_heartbeat_write_lock = threading.Lock()

_STATE_WATCH_MUTEX_NAME = os.environ.get(
    "MM_STATE_WATCH_MUTEX", "Local\\mm_assist_state_watch_singleton"
)
_state_watch_mutex_handle: Any | None = None


def try_acquire_state_watch_singleton() -> bool:
    """同一时刻只允许一个 state-watch。成功持锁则进程内常驻；失败返回 False。

    Windows：CreateMutex；非 Windows：退化用心跳 pid（尽力而为）。
    """
    global _state_watch_mutex_handle
    if _state_watch_mutex_handle is not None:
        return True
    name = os.environ.get("MM_STATE_WATCH_MUTEX", _STATE_WATCH_MUTEX_NAME)
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32

        handle = kernel32.CreateMutexW(None, True, name)
        if not handle:
            return False
        ERROR_ALREADY_EXISTS = 183
        if int(kernel32.GetLastError()) == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        _state_watch_mutex_handle = handle
        return True

    try:
        raw = heartbeat_path().read_text(encoding="utf-8")
        data = json.loads(raw)
        pid = int(data.get("pid") or 0)
        if pid > 0 and pid != os.getpid() and _pid_alive(pid):
            return False
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    _state_watch_mutex_handle = True  # type: ignore[assignment]
    return True


def _repo_root() -> Path:
    from mm_assist.config import ROOT

    return ROOT


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def job_path(root: Path | None = None) -> Path:
    base = root or _repo_root()
    return base / "logs" / "state_bar_job.json"


def heartbeat_path(root: Path | None = None) -> Path:
    base = root or _repo_root()
    return base / "logs" / _HEARTBEAT_NAME


def write_state_watch_heartbeat(
    *,
    pid: int | None = None,
    root: Path | None = None,
) -> Path:
    """state-watch 启动/主循环调用：写 logs/state_watch.heartbeat.json。"""
    p = heartbeat_path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pid": int(pid if pid is not None else os.getpid()),
        "updated_at": _utc_now(),
        "updated_at_unix": time.time(),
    }
    tmp = p.with_suffix(".tmp")

    with _heartbeat_write_lock:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(p)
    return p


def clear_state_watch_heartbeat(root: Path | None = None) -> None:
    p = heartbeat_path(root)
    try:
        p.unlink(missing_ok=True)
    except OSError as exc:
        log.debug("clear heartbeat: %s", exc)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":

        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if handle:
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        return False
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


def click_owner_block_reason() -> str:
    """状态栏心跳进程或 10h 泵持有键鼠时，其它进程/线程不得点。pytest 放行。"""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return ""
    hb_pid = 0
    try:
        data = json.loads(heartbeat_path().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            hb_pid = int(data.get("pid") or 0)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        hb_pid = 0
    me = os.getpid()
    if hb_pid > 0 and hb_pid != me and _pid_alive(hb_pid):
        return f"状态栏 pid={hb_pid} 持有键鼠，外进程禁点"
    try:
        from mm_assist.life_plan.bar_ui import pump_is_current_thread, pump_thread_alive
    except Exception:
        return ""
    if pump_thread_alive() and not pump_is_current_thread():
        return "10h 泵持有键鼠，其它线程禁点"
    return ""


def require_state_watch_running(
    *,
    max_age_s: float = HEARTBEAT_MAX_AGE_S,
    root: Path | None = None,
) -> dict[str, Any]:
    """开测前确认 state-watch 在跑；无心跳/过期/pid 已死则 raise RuntimeError。

    返回心跳 payload（含 pid / updated_at / age_s）。
    """
    p = heartbeat_path(root)
    if not p.is_file():
        raise RuntimeError(
            "FAIL: state-watch 未运行（无 logs/state_watch.heartbeat.json）；"
            "请先：python -m mm_assist spawn-hidden -- watch --interval 0.5"
        )
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"FAIL: state-watch 心跳不可读: {exc}") from exc
    if not isinstance(raw, dict):
        raise RuntimeError("FAIL: state-watch 心跳格式无效")
    try:
        ts = float(raw.get("updated_at_unix") or 0.0)
    except (TypeError, ValueError) as exc:
        raise RuntimeError("FAIL: state-watch 心跳缺 updated_at_unix") from exc
    age = time.time() - ts
    if age > float(max_age_s):
        raise RuntimeError(
            f"FAIL: state-watch 心跳过期 age={age:.1f}s > {max_age_s}s；"
            "请确认 state-watch 仍在跑"
        )
    try:
        pid = int(raw.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if not _pid_alive(pid):
        raise RuntimeError(
            f"FAIL: state-watch 心跳 pid={pid} 已不存在（僵死文件）；"
            "请重启：python -m mm_assist spawn-hidden -- watch --interval 0.5"
        )
    out = dict(raw)
    out["age_s"] = age
    return out


def empty_job(*, action: str = "", method: str = "B") -> dict[str, Any]:
    return {
        "id": _utc_now(),
        "action": action,
        "method": method,
        "args": {},
        "status": "idle",
        "result": None,
        "error": None,
        "auto_start_s": DEFAULT_AUTO_START_S,
        "title": "",
        "need_ui": "",
        "updated_at": _utc_now(),
    }


def resolve_need_ui(action: str, need_ui: str | None = None) -> str:
    """开测前「需要界面」文案；显式优先，否则用 DEFAULT_NEED_UI。"""
    text = str(need_ui or "").strip()
    if text:
        return text
    return str(DEFAULT_NEED_UI.get(str(action or "").strip()) or "").strip()


def open_test_job(
    action: str,
    *,
    method: str = "B",
    args: dict[str, Any] | None = None,
    title: str = "",
    need_ui: str = "",
    auto_start_s: float = DEFAULT_AUTO_START_S,
    path: Path | None = None,
) -> dict[str, Any]:
    """打开只读采证 job：本仓只允许 method=B。

    B：``await_start``，状态栏【开始采集】后再 queued。
    禁止盲 Sleep 代替按钮。方法 A / LIVE 动作一律拒绝。
    """
    action = str(action or "").strip()
    if action not in KNOWN_ACTIONS:
        raise ValueError(f"未知 action={action!r}；已知 {sorted(KNOWN_ACTIONS)}")
    if action in LIVE_ACTIONS:
        raise ValueError(f"FAIL-CLOSED: 只读 profile 禁止 LIVE action={action!r}")
    need = resolve_need_ui(action, need_ui)
    if not need:
        raise ValueError(
            f"open_test_job 须标明 need_ui（需要的界面状态）；action={action!r}"
        )
    args_out = dict(args or {})
    if "pair_id" in args_out and args_out["pair_id"] is not None:
        args_out["pair_id"] = str(args_out["pair_id"])
    if "pair_role" in args_out and args_out["pair_role"] is not None:
        args_out["pair_role"] = str(args_out["pair_role"])
    method_u = str(method or "B").strip().upper() or "B"
    if method_u != "B":
        raise ValueError(
            f"FAIL-CLOSED: 只读 profile 禁止 method={method_u!r}；仅允许 method='B'"
        )
    job = empty_job(action=action, method=method_u)
    job["status"] = "await_start"
    job["args"] = args_out
    try:
        job["auto_start_s"] = float(auto_start_s)
    except (TypeError, ValueError):
        job["auto_start_s"] = DEFAULT_AUTO_START_S
    if method_u == "B":
        job["auto_start_s"] = 0.0
    job["title"] = str(title or action)
    job["need_ui"] = need
    job["result"] = None
    job["error"] = None
    save_job(job, path)
    return job


def ui_fine_sample_confidence(
    *,
    ui_params: str | None,
    icon_errors: list[str] | None = None,
    icons: list[Any] | None = None,
    stop_visible: bool | None = None,
    pair_role: str | None = None,
    need_icon_corroboration: bool = True,
    panel_probe: dict[str, Any] | None = None,
) -> Literal["high", "low"]:
    params = str(ui_params or "").strip()
    if not params or params == "—":
        return "low"
    errs = list(icon_errors or [])

    role = str(pair_role or "").strip().lower()

    panel_roles = (
        "map_open",
        "map_on",
        "map_closed",
        "map_off",
        "profile_open",
        "craft_open",
        "craft_closed",
        "dlg_open",
        "dlg_closed",
    )
    if role in panel_roles:
        need_icon_corroboration = False
    elif any("wall_timeout" in str(e) for e in errs):
        return "low"
    if need_icon_corroboration and not icons:
        return "low"
    if not role:
        return "high"

    probe = panel_probe or {}


    if role in ("moving", "stopped"):
        if stop_visible is not (role == "moving"):
            return "low"
    elif role in ("combat", "noncombat"):
        if ("cbt=1" in params) != (role == "combat") or (role == "noncombat" and "cbt=0" not in params):
            return "low"
    elif role in ("map_open", "map_on"):
        if probe:
            if probe.get("map_open") is not True:
                return "low"
            if probe.get("profile_open") is True:
                return "low"
        elif "map=1" not in params:
            return "low"
        elif "prf=1" in params:
            return "low"
    elif role in ("map_closed", "map_off"):
        if probe:
            if probe.get("map_open") is not False:
                return "low"
        elif "map=0" not in params:
            return "low"
    elif role == "profile_open":
        if probe:
            if probe.get("profile_open") is not True:
                return "low"
            if probe.get("map_open") is True:
                return "low"
            live_n = probe.get("profile_live_n")
            if live_n is not None:
                try:
                    if int(live_n) < 2:
                        return "low"
                except (TypeError, ValueError):
                    return "low"
        else:
            if "prf=1" not in params:
                return "low"
            if "map=1" in params:
                return "low"
    elif role in ("craft_open", "craft_closed"):
        if probe.get('craft_open') is not (role=='craft_open'):
            return "low"
    elif role in ("dlg_open", "dlg_closed"):
        names = [str(x) for x in (probe.get("ui_stack_names") or [])]
        if (probe.get("dialog_active") is True or "DialogueInteractionUIState" in names) != (role == "dlg_open"):
            return "low"
    return "high"


def advance_job_gate(
    *,
    to: str,
    path: Path | None = None,
    expected_id: str | None = None,
) -> dict[str, Any]:
    """状态栏按钮推进 B 闸门（docs/TESTING.md：先确认界面再采集）。

    - ``await_capture``：await_start → 旧两步闸门兼容
    - ``queued`` / ``manual``：await_start 或 await_capture → 开始采集
    - ``idle``：等待/执行中/完成 → 停止
    """
    to = str(to or "").strip()
    job = load_job(path)
    if expected_id is not None and str(job.get("id") or "") != str(expected_id):
        return job
    st = str(job.get("status") or "idle")
    if to == "await_capture":
        if st != "await_start":
            return job
        job["status"] = "await_capture"
    elif to in ("queued", "manual"):
        if st not in ("await_start", "await_capture"):
            return job
        job["status"] = "queued"
    elif to == "idle":
        if st not in (
            "await_start",
            "await_capture",
            "queued",
            "running",
            "ok",
            "fail",
        ):
            return job
        job["status"] = "idle"
    elif to == "await_start":
        return job
    else:
        raise ValueError(f"非法 gate to={to!r}")
    save_job(job, path)
    return job


def load_job(path: Path | None = None) -> dict[str, Any]:
    p = path or job_path()
    if not p.is_file():
        return empty_job()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("state_bar_job load fail: %s", exc)
        return empty_job()
    if not isinstance(raw, dict):
        return empty_job()
    job = empty_job()
    job.update({k: raw.get(k, job.get(k)) for k in job})

    for extra in (
        "result",
        "error",
        "auto_start_s",
        "title",
        "need_ui",
        "id",
        "action",
        "method",
    ):
        if extra in raw and extra not in job:
            job[extra] = raw[extra]
    job["args"] = raw.get("args") if isinstance(raw.get("args"), dict) else {}
    job["need_ui"] = str(raw.get("need_ui") or job.get("need_ui") or "")
    try:
        job["auto_start_s"] = float(raw.get("auto_start_s", job.get("auto_start_s") or DEFAULT_AUTO_START_S))
    except (TypeError, ValueError):
        job["auto_start_s"] = DEFAULT_AUTO_START_S
    job["title"] = str(raw.get("title") or job.get("title") or "")
    st = str(job.get("status") or "idle")
    if st not in JOB_STATUSES:
        job["status"] = "idle"
    return job


def save_job(job: dict[str, Any], path: Path | None = None) -> Path:
    p = path or job_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    out = dict(job)
    out["updated_at"] = _utc_now()
    text = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    tmp = p.with_suffix(".tmp")
    last_exc: OSError | None = None
    for attempt in range(6):
        try:
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(p)
            return p
        except OSError as exc:

            last_exc = exc
            time.sleep(0.02 * (attempt + 1))
    try:
        p.write_text(text, encoding="utf-8")
        return p
    except OSError:
        if last_exc is not None:
            raise last_exc
        raise


def claim_queued(job: dict[str, Any]) -> dict[str, Any] | None:
    """若 status=queued 则改为 running 并返回副本；否则 None。"""
    if str(job.get("status") or "") != "queued":
        return None
    action = str(job.get("action") or "").strip()
    if not action:
        job = dict(job)
        job["status"] = "fail"
        job["error"] = "queued 但缺 action"
        return job
    out = dict(job)
    out["status"] = "running"
    out["error"] = None
    return out


def finish_job(
    job: dict[str, Any],
    *,
    ok: bool,
    result: Any = None,
    error: str | None = None,
) -> dict[str, Any]:
    out = dict(job)
    out["status"] = "ok" if ok else "fail"
    out["result"] = result
    out["error"] = None if ok else (error or "fail")
    return out


@dataclass
class JobContext:
    """state-watch 注入的运行时句柄。"""

    cfg: Any
    win: Any
    mon: Any = None
    equip_r: Any = None
    fac_r: Any = None
    hud: Any = None
    extra: dict[str, Any] = field(default_factory=dict)


def _action_mem_warm_retry(ctx: JobContext, args: dict[str, Any]) -> dict[str, Any]:
    del args
    if ctx.mon is None:
        return {"ok": False, "error": "无 SceneMonitor"}
    win = ctx.win
    errors: list[str] = []
    try:
        warm = ctx.mon._scene_mem.read(hwnd=win.hwnd, allow_scan=True)
        status = getattr(warm, "status", None)
        if status not in ("ok", "cached", True) and getattr(warm, "error", None):
            errors.append(str(getattr(warm, "error", status)))
    except Exception as exc:
        errors.append(f"scene:{exc}")
    if ctx.equip_r is not None:
        try:
            es = ctx.equip_r.read(allow_scan=True, enrich=False)
            if es and ctx.hud is not None:
                ctx.hud.push_equip(es)
            if es and es.error:
                errors.append(f"equip:{es.error}")
        except Exception as exc:
            errors.append(f"equip:{exc}")
    if ctx.fac_r is not None:
        try:
            fs = ctx.fac_r.read(allow_scan=True)
            if fs and ctx.hud is not None:
                ctx.hud.push_facility(fs)
            if fs and fs.error:
                errors.append(f"facility:{fs.error}")
        except Exception as exc:
            errors.append(f"facility:{exc}")
    if errors:
        return {"ok": False, "error": "; ".join(errors)[:240], "detail": errors}
    return {"ok": True, "detail": "mem_warm_ok"}


def _action_benchmark_memory(ctx: JobContext, args: dict[str, Any]) -> dict[str, Any]:
    from mm_assist.benchmarks.memory import run_live_memory_benchmark

    hwnd = int(getattr(ctx.win, "hwnd", 0) or 0)
    warmup = int(args.get("warmup") or 2)
    repeats = int(args.get("repeats") or 8)
    include_heap = bool(args.get("include_heap", True))
    usb_safe = bool(args.get("usb_safe", True))
    out = run_live_memory_benchmark(
        hwnd=hwnd,
        warmup=warmup,
        repeats=repeats,
        include_heap=include_heap,
        usb_safe=usb_safe,
    )
    return {"ok": True, "detail": out}




def _action_readonly_ui_fine(ctx: JobContext, args: dict[str, Any]) -> dict[str, Any]:
    """复用状态栏的只读界面采样。"""
    if str(args.get("entry_id") or "").strip():
        return {"ok": False, "error": "hud_entry_calibration_retired"}
    if args.get("probe_menu"):
        return {"ok": False, "error": "menu_image_probe_retired"}

    pair_id = args.get("pair_id")
    pair_role = args.get("pair_role")
    from mm_assist.memory.readers.hud_action import Il2CppHudActionReader
    from mm_assist.memory.readers.hud_icons import Il2CppHudMainIconsReader
    from mm_assist.perception.scene import format_ui_params, format_ui_relation, classify_ui_mode
    from mm_assist.perception.ui_fine import (
        HudIconSummary,
        classify_fine_ui,
        format_fine_ui,
        summarize_hud_action,
        summarize_hud_icons,
        verdict_to_dict,
    )

    if ctx.mon is None:
        return {"ok": False, "error": "无 SceneMonitor（readonly_ui_fine 须经 state-watch 派发）"}

    cw = int(getattr(ctx.win, "width", 1920) or 1920)
    ch = int(getattr(ctx.win, "height", 1440) or 1440)
    hwnd = getattr(ctx.win, "hwnd", None)

    role_early = str(args.get("pair_role") or "").strip().lower()
    node_early = str(args.get("node_id") or "").strip()
    scene = ctx.mon._scene_mem


    if role_early in (
        "map_open",
        "map_on",
        "profile_open",
        "map_closed",
        "map_town",
        "map_region",
        "map_continent",
        "map_dungeon",
        "map_moongate",
        "craft_open",
        "craft_closed",
        "dlg_open",
        "dlg_closed",
    ) or node_early == "map_dunbarton":
        try:
            from mm_assist.memory.readers.scene import (
                _PAIR_UI_SYNC_LIMITS,
                _PAIR_UI_SYNC_WALL_S,
            )


            if role_early.startswith("map") or node_early == "map_dunbarton" or role_early in (
                "profile_open",
                "map_on",
                "map_off",
            ):
                scene._sync_rescan_types(
                    {"MapUIVisibleComponent": 192},
                    max_wall_s=40.0,
                )
            scene._sync_rescan_types(
                {
                    k: v
                    for k, v in dict(_PAIR_UI_SYNC_LIMITS).items()
                    if k != "MapUIVisibleComponent"
                },
                max_wall_s=max(10.0, float(_PAIR_UI_SYNC_WALL_S)),
            )
        except Exception:
            pass
        ms = scene.read(
            hwnd=hwnd, allow_scan=False, refresh_ui=False, lean_ui_refresh=True
        )

        if role_early.startswith("map") and (
            ms is None or getattr(ms, "map_open", None) is None
        ):
            try:
                scene._sync_rescan_types(
                    {"MapUIVisibleComponent": 192}, max_wall_s=25.0
                )
                ms = scene.read(
                    hwnd=hwnd, allow_scan=False, refresh_ui=False, lean_ui_refresh=True
                )
            except Exception:
                pass
    else:

        ms = scene.read(
            hwnd=hwnd, allow_scan=False, refresh_ui=False, lean_ui_refresh=False
        )

    summary: HudIconSummary | None = None
    icon_src = "none"
    icon_cache_age_s: float | None = None
    icon_lock = getattr(ctx.mon, "_icon_lock", None)

    max_cache_age_s = 3.0
    max_scan_ms = 5000.0

    def _cache_usable(s: HudIconSummary | None, last_ts: float) -> bool:
        if s is None or not s.has_any():
            return False

        usable_btn = False
        for v in (s.menu_esc, s.inventory):
            if v is not None and v.state in ("Show", "Hide", "Combat"):
                usable_btn = True
                break
        if not usable_btn:
            return False
        age = time.time() - float(last_ts or 0.0)
        if age < 0 or age > max_cache_age_s:
            return False
        if float(s.age_ms or 0.0) > max_scan_ms:
            return False
        return True


    wait_deadline = time.time() + 30.0
    while time.time() < wait_deadline:
        busy = False
        last_ts = 0.0
        if icon_lock is not None:
            with icon_lock:
                busy = bool(getattr(ctx.mon, "_icon_busy", False))
                cached = getattr(ctx.mon, "_icon_summary", None)
                last_ts = float(getattr(ctx.mon, "_icon_last_ts", 0.0) or 0.0)
                if _cache_usable(cached, last_ts):
                    summary = cached
                    icon_src = "mon_cache"
                    icon_cache_age_s = time.time() - last_ts
        else:
            cached = getattr(ctx.mon, "_icon_summary", None)
            last_ts = float(getattr(ctx.mon, "_icon_last_ts", 0.0) or 0.0)
            if _cache_usable(cached, last_ts):
                summary = cached
                icon_src = "mon_cache"
                icon_cache_age_s = time.time() - last_ts
        if summary is not None:
            break
        if busy:
            time.sleep(0.25)
            continue
        break

    if summary is None:
        icons_r = getattr(ctx.mon, "_icon_reader", None)
        if icons_r is None:
            icons_r = Il2CppHudMainIconsReader(max_per_kind=8)
            ctx.mon._icon_reader = icons_r
        if icon_lock is not None:
            with icon_lock:
                ctx.mon._icon_busy = True
        try:
            frame = icons_r.capture(
                client_w=cw, client_h=ch, need_rect=False, max_wall_s=2.5
            )
            summary = summarize_hud_icons(frame)
            icon_src = "capture"
            icon_cache_age_s = 0.0
            if icon_lock is not None:
                with icon_lock:
                    ctx.mon._icon_summary = summary
                    ctx.mon._icon_last_ts = time.time()
        finally:
            if icon_lock is not None:
                with icon_lock:
                    ctx.mon._icon_busy = False

    assert summary is not None
    action = None
    action_src = "none"
    action_age_ms: float | None = None


    wait_act = time.time() + 2.0
    while time.time() < wait_act:
        busy = False
        if icon_lock is not None:
            with icon_lock:
                busy = bool(getattr(ctx.mon, "_icon_busy", False))
        else:
            busy = bool(getattr(ctx.mon, "_icon_busy", False))
        if not busy:
            break
        time.sleep(0.1)

    sample_ar = Il2CppHudActionReader(max_ui=24, max_buttons=128)
    try:
        aframe = sample_ar.capture(
            client_w=cw,
            client_h=ch,
            need_rect=False,
            max_wall_s=8.0,
            stop_on_strong=False,
        )
        if aframe is not None:
            action = summarize_hud_action(aframe)
            action_src = "capture"
            action_age_ms = float(getattr(aframe, "age_ms", 0.0) or 0.0)
            if icon_lock is not None:
                with icon_lock:
                    ctx.mon._action_summary = action
                    ctx.mon._action_last_ts = time.time()
            else:
                ctx.mon._action_summary = action
                ctx.mon._action_last_ts = time.time()
    except Exception:
        action = None
    finally:
        try:
            sample_ar.close()
        except Exception:
            pass

    if action is None:
        if icon_lock is not None:
            with icon_lock:
                action = getattr(ctx.mon, "_action_summary", None)
                action_ts = float(getattr(ctx.mon, '_action_last_ts', 0) or 0)
        else:
            action = getattr(ctx.mon, "_action_summary", None)
            action_ts = float(getattr(ctx.mon, '_action_last_ts', 0) or 0)
        if not 0 <= time.time()-action_ts <= 3:action = None
        if action is not None:
            action_src = "mon_cache"

    stack = ctx.mon._bind_stack(ms)
    verdict = classify_fine_ui(ms, summary)
    ui, detail, lv, geo, mem_ui, mem_geo, ui_src = classify_ui_mode(ms)
    mem_stop = getattr(action, "stop_visible", None) if action else None

    merged_stop = mem_stop if type(mem_stop) is bool else None
    stop_src = 'memory' if merged_stop is not None else 'none'

    icon_rows: list[dict[str, Any]] = []
    for key, view in (
        ("esc", summary.menu_esc),
        ("inv", summary.inventory),
        ("lb", summary.left_bottom),
        ("cam", summary.camera),
    ):
        if view is None:
            continue
        icon_rows.append(
            {
                "key": key,
                "state": view.state,
                "interactable": view.interactable,
                "short": view.short(),
            }
        )

    stop_vis = merged_stop
    ui_params = format_ui_params(ms, icons=summary, action=action)
    icon_errors = list(summary.errors)
    role_s = str(pair_role) if pair_role is not None else None

    panel_probe: dict[str, Any] = {
        "combat_mode_ui": getattr(ms, "combat_mode_ui", None) if ms else None,
        "combat_state": getattr(ms, "combat_state", None) if ms else None,
        "in_combat": getattr(ms, "in_combat", None) if ms else None,
        "menu_open": getattr(ms, "menu_open", None) if ms else None,
        "dialog_active": getattr(ms, "dialog_active", None) if ms else None,
        "ui_stack_names": list(getattr(ms, "ui_stack_names", ()) or []) if ms else [],
        "map_open": getattr(ms, "map_open", None) if ms else None,
        "map_type": getattr(ms, "map_type", None) if ms else None,
        "map_type_name": getattr(ms, "map_type_name", None) if ms else None,
        "minimap_visible": getattr(ms, "minimap_visible", None) if ms else None,
        "profile_open": getattr(ms, "profile_open", None) if ms else None,
        "profile_live_n": getattr(ms, "profile_live_n", None) if ms else None,
        "craft_hub_category": getattr(ms, "craft_hub_category", None) if ms else None,
        "side_nav_open": getattr(ms, "side_nav_open", None) if ms else None,
    }
    try:
        panel_probe["map_vis_raw"] = scene._flag_or(
            "MapUIVisibleComponent", "MapUIVisible.IsVisible"
        )
        panel_probe["np_live_tops"] = scene.dump_ui_state_live_tops(
            "NewProfileUIState", limit=16
        )
        panel_probe["craft_hub_live"] = scene.dump_ui_state_live_tops(
            "CraftingHubUIState", limit=16
        )
        panel_probe["craft_hub_diag"] = scene.craft_hub_diag()
        panel_probe["obj_n"] = {
            t: len(scene._objs.get(t) or [])
            for t in (
                "MapUIVisibleComponent",
                "NewProfileUIState",
                "SideNavigationUIState",
                "CraftingHubUIState",
            )
        }
    except Exception:
        pass


    stack_fresh = bool(stack.ready and not stack.error and native_sample_age_valid(time.time()-stack.sampled_ts))
    category = stack.craft_current_category if stack.craft_current_category is not None else stack.craft_category
    craft_present = any(name.startswith(('Crafting','Altering')) for name in stack.names)
    craft_open = None
    if stack_fresh:
        if type(category) is int and category in (1,2,3) and craft_present:craft_open = True
        elif not craft_present:craft_open = False
    panel_probe['craft_open'] = craft_open
    panel_probe["stop_visible"] = stop_vis

    conf = ui_fine_sample_confidence(
        ui_params=ui_params,
        icon_errors=icon_errors,
        icons=icon_rows,
        stop_visible=stop_vis,
        pair_role=role_s,
        need_icon_corroboration=True,
        panel_probe=panel_probe,
    )
    out_detail: dict[str, Any] = {
        "ui_fine": format_fine_ui(verdict),
        "verdict": verdict_to_dict(verdict),
        "ui_params": ui_params,
        "ui_relation": format_ui_relation(ms, ui, detail),
        "coarse_ui": ui,
        "coarse_src": ui_src,
        "mem_ui": mem_ui,
        "geo": geo,
        "map_level": lv,
        "mem_geo": mem_geo,
        "icons": icon_rows,
        "icon_scan_ms": summary.age_ms,
        "icon_cache_age_s": icon_cache_age_s,
        "icon_errors": icon_errors,
        "icon_src": icon_src,
        "action_src": action_src,
        "action_scan_ms": action_age_ms,
        "stop_visible": stop_vis,
        "stop_src": stop_src,
        "travel_pixel": None,
        "confidence": conf,
        "client": {"w": cw, "h": ch},
        "combat_probe": panel_probe,
        "panel_probe": panel_probe,
    }

    if pair_id is not None:
        out_detail["pair_id"] = str(pair_id)
    if pair_role is not None:
        out_detail["pair_role"] = str(pair_role)
    return {"ok": True, "detail": out_detail}


_DISPATCH: dict[str, Callable[[JobContext, dict[str, Any]], dict[str, Any]]] = {
    "mem_warm_retry": _action_mem_warm_retry,
    "readonly_ui_fine": _action_readonly_ui_fine,
    "benchmark_memory": _action_benchmark_memory,
}


def run_action(
    action: str,
    ctx: JobContext,
    args: dict[str, Any] | None = None,
    *,
    method: str = "A",
) -> dict[str, Any]:
    method_u = str(method or "B").strip().upper() or "B"
    if method_u != "B":
        return {
            "ok": False,
            "error": f"FAIL-CLOSED: 只读 profile 禁止 method={method_u!r}",
        }
    if action in LIVE_ACTIONS:
        return {
            "ok": False,
            "error": f"FAIL-CLOSED: 只读 profile 禁止 LIVE action={action!r}",
        }
    fn = _DISPATCH.get(action)
    if fn is None:
        return {"ok": False, "error": f"未知 action={action!r}；已知 {sorted(KNOWN_ACTIONS)}"}
    try:
        return fn(ctx, args or {})
    except SystemExit as exc:

        return {"ok": False, "error": f"SystemExit:{exc}"}
    except Exception as exc:
        log.exception("state_bar_job action=%s", action)
        return {"ok": False, "error": f"{type(exc).__name__}:{exc}"}


class JobWatcher:
    """供 state-watch 主循环轮询：queued → 后台线程执行 → 写回。"""

    def __init__(
        self,
        ctx_factory: Callable[[], JobContext],
        *,
        path: Path | None = None,
        on_status: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self._ctx_factory = ctx_factory
        self._path = path or job_path()
        self._on_status = on_status
        self._lock = threading.Lock()
        self._busy = False
        self._last_ui: dict[str, Any] = empty_job()
        self._last_push_sig: tuple[Any, ...] | None = None

    @staticmethod
    def _job_sig(job: dict[str, Any]) -> tuple[Any, ...]:
        return (
            job.get("id"),
            job.get("status"),
            job.get("action"),
            job.get("title"),
            job.get("method"),
            job.get("error"),
            job.get("need_ui"),
        )

    def _emit(self, job: dict[str, Any]) -> None:
        if not self._on_status:
            return
        sig = self._job_sig(job)
        if sig == self._last_push_sig:
            return
        self._last_push_sig = sig
        self._on_status(job)

    @property
    def last_ui(self) -> dict[str, Any]:
        return dict(self._last_ui)

    @property
    def busy(self) -> bool:
        with self._lock:
            return bool(self._busy)

    def poll_once(self) -> None:
        with self._lock:
            if self._busy:
                return
            job = load_job(self._path)
            self._last_ui = job
            claimed = claim_queued(job)
            if claimed is None:
                self._emit(job)
                return
            if str(claimed.get("status")) == "fail":
                save_job(claimed, self._path)
                self._last_ui = claimed
                self._emit(claimed)
                return
            save_job(claimed, self._path)
            self._last_ui = claimed
            self._busy = True
            self._emit(claimed)

        def _worker() -> None:
            method = str(claimed.get("method") or "B").strip().upper() or "B"
            try:
                ctx = self._ctx_factory()
                action = str(claimed.get("action") or "")
                args = claimed.get("args") if isinstance(claimed.get("args"), dict) else {}
                out = run_action(action, ctx, args, method=method)
                ok = bool(out.get("ok"))
                finished = finish_job(
                    claimed,
                    ok=ok,
                    result=out.get("detail", out),
                    error=None if ok else str(out.get("error") or "fail"),
                )
                save_job(finished, self._path)
                self._last_ui = finished
                self._emit(finished)
            finally:
                with self._lock:
                    self._busy = False

        threading.Thread(target=_worker, name="state-bar-job", daemon=True).start()
