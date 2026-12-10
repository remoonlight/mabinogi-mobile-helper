"""Read-only, bounded overnight diagnostics from the existing status files."""
import argparse
import json
import time
from datetime import datetime
from pathlib import Path


def read(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def sample(logs, now):
    ready = read(logs / "state_watch_ready.json")
    ui = read(logs / "state_watch_ui.json")
    age = now - float(ready.get("updated_at_unix") or 0)
    pid = ready.get("pid")
    if not pid or not 0 <= age <= 20 or ui.get("pid") != pid:
        return {"state": "telemetry_unavailable", "watch_pid": pid}
    if not 0 <= now - float(ui.get("ts_unix") or 0) <= 20:
        return {"state": "telemetry_unavailable", "watch_pid": pid}
    plans = read(logs / "life_execution_12h.json").get("plans", ())
    same = [p for p in plans if p.get("pid") == pid]
    last = same[-1] if same else {}
    run = last.get("run_started_at")
    same = [p for p in same if p.get("run_started_at") == run][-6:]
    failures = [p for p in same if p.get("status") in ("skipped", "failed")]
    return {
        "state": "observed",
        "watch_pid": pid,
        "game_pid": (ui.get("memory_process") or {}).get("pid"),
        "ready_age_s": round(age, 1),
        "node": ui.get("family"),
        "stp": ui.get("stp"),
        "position": ui.get("mem_xy"),
        "plan": {k: last.get(k) for k in ("run_started_at", "plan_id", "plan", "status", "updated_at")},
        "phase": (last.get("segments") or [{}])[-1].get("phase"),
        "recent_failures": [{k: p.get(k) for k in ("plan_id", "result", "updated_at")} for p in failures],
    }


def run(logs, output, minutes, interval_s=300):
    until = time.monotonic() + minutes * 60
    previous_key, unchanged_since = None, None
    with output.open("a", encoding="utf-8", buffering=1) as f:
        while True:
            started = time.monotonic()
            row = sample(logs, time.time())
            plan = row.get("plan", {})
            key = (tuple(row.get(k) for k in ("state", "watch_pid", "game_pid", "node", "stp", "position", "phase"))
                   + tuple(plan.get(k) for k in ("run_started_at", "plan_id", "status")))
            if key != previous_key:
                previous_key, unchanged_since = key, started
            row["check"] = ("telemetry_gap" if row["state"] != "observed" else
                            "review_possible_stall" if plan.get("status") == "running"
                            and started - unchanged_since >= 300 else
                            "no_active_plan_observed" if plan.get("status") != "running" else
                            "observed")
            row["interval_s"] = interval_s
            row["at"] = datetime.now().astimezone().isoformat()
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            remaining = until - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(remaining, max(0, interval_s - (time.monotonic() - started))))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--minutes", type=int, required=True, choices=range(0, 721), metavar="0..720")
    p.add_argument("--interval-s", type=int, choices=(60, 300), default=300)
    p.add_argument("--logs", type=Path, default=Path("logs"))
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run(a.logs, a.output, a.minutes, a.interval_s)

