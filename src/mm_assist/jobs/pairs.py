"""成对只读采证。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from mm_assist.jobs.bar import open_test_job

_PAIR_SPECS: dict[str, list[dict[str, str]]] = {
    "stop": [
        {
            "pair_role": "moving",
            "need_ui": "非战斗界面·动作中（停止钮可见 stp=1）",
            "title": "成对·动作中",
        },
        {
            "pair_role": "stopped",
            "need_ui": "非战斗界面·非动作（停止钮消失 stp=0）",
            "title": "成对·非动作",
        },
    ],
    "combat": [
        {
            "pair_role": "noncombat",
            "need_ui": "非战斗主界面",
            "title": "成对·非战斗",
        },
        {
            "pair_role": "combat",
            "need_ui": "战斗界面",
            "title": "成对·战斗",
        },
    ],
    "map": [
        {
            "pair_role": "map_closed",
            "need_ui": "主界面，地图、背包、对话与製作窗口关闭",
            "title": "成对·关图",
        },
        {
            "pair_role": "map_open",
            "need_ui": "地图画布可见，人物界面关闭",
            "title": "成对·开图",
        },
    ],
    "map_profile": [
        {
            "pair_role": "map_open",
            "need_ui": "地图画布可见，人物、背包与对话窗口关闭",
            "title": "成对·地图",
        },
        {
            "pair_role": "profile_open",
            "need_ui": "人物界面，地图、对话与製作窗口关闭",
            "title": "成对·人物",
        },
    ],
    "map_layers": [
        {
            "pair_role": "map_closed",
            "need_ui": "非战斗主界面，地图关闭",
            "title": "图层·关图HUD",
        },
        {
            "pair_role": "map_town",
            "need_ui": "城镇地图，如杜巴頓",
            "title": "图层·城镇",
        },
        {
            "pair_role": "map_continent",
            "need_ui": "开图·欧拉大陆总图（MapType≈1；大陆画布；顶栏歐拉大陸）",
            "title": "图层·大陆",
        },
        {
            "pair_role": "map_dungeon",
            "need_ui": "开图·地下城层（MapType≈3；若当前进得去）",
            "title": "图层·地下城",
        },
        {
            "pair_role": "map_moongate",
            "need_ui": "开图·月亮门层（MapType≈4；若当前进得去）",
            "title": "图层·月亮门",
        },
    ],
    "craft": [
        {
            "pair_role": "craft_closed",
            "need_ui": "非战斗主界面，製作、菜单、背包、对话与地图窗口关闭",
            "title": "成对·关制作",
        },
        {
            "pair_role": "craft_open",
            "need_ui": "製作→加工六卡总览",
            "title": "成对·开制作",
        },
    ],
    "dlg": [
        {
            "pair_role": "dlg_closed",
            "need_ui": "主界面，对话、修理与背包窗口关闭",
            "title": "成对·非对话",
        },
        {
            "pair_role": "dlg_open",
            "need_ui": "NPC对话，选项与結束可见",
            "title": "成对·对话",
        },
    ],
}

PAIR_KINDS = frozenset(_PAIR_SPECS)


def _utc_pair_id(prefix: str) -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"{prefix}_{stamp}"


def perceive_pair_job_specs(
    pair_kind: str,
    *,
    pair_id: str | None = None,
) -> list[dict[str, Any]]:
    """返回各态的采证参数。"""
    kind = str(pair_kind or "").strip().lower()
    if kind not in _PAIR_SPECS:
        raise ValueError(f"未知 pair_kind={pair_kind!r}；已知 {sorted(PAIR_KINDS)}")
    pid = str(pair_id).strip() if pair_id else _utc_pair_id(kind)
    out: list[dict[str, Any]] = []
    for frame in _PAIR_SPECS[kind]:
        role = frame["pair_role"]
        args: dict[str, Any] = {
            "pair_id": pid,
            "pair_role": role,
        }
        out.append(
            {
                "action": "readonly_ui_fine",
                "method": "B",
                "need_ui": frame["need_ui"],
                "title": frame["title"],
                "args": args,
            }
        )
    return out


def open_perceive_sample(
    *,
    pair_id: str,
    pair_role: str,
    need_ui: str,
    title: str | None = None,
    path: Path | None = None,
    probe_menu: bool = False,
) -> dict[str, Any]:
    """创建一态的只读采证任务。"""
    if probe_menu:raise ValueError("menu_image_probe_retired")
    role = str(pair_role or "").strip()
    pid = str(pair_id or "").strip()
    if not pid:
        raise ValueError("open_perceive_sample 须提供 pair_id")
    if not role:
        raise ValueError("open_perceive_sample 须提供 pair_role")
    need = str(need_ui or "").strip()
    if not need:
        raise ValueError("open_perceive_sample 须标明 need_ui")
    args: dict[str, Any] = {"pair_id": pid, "pair_role": role}
    return open_test_job(
        "readonly_ui_fine",
        method="B",
        need_ui=need,
        title=str(title or f"perceive·{role}"),
        args=args,
        path=path,
    )


_PAIR_ARCHIVE_STEMS: dict[str, dict[str, str]] = {
    "craft": {"craft_closed": "craft_closed", "craft_open": "craft_open"},
}


def pair_capture_dir(pair_id: str, *, root: Path | None = None) -> Path:
    """成对采证归档目录 ``knowledge/captures/{pair_id}/``。"""
    from mm_assist.config import ROOT

    pid = str(pair_id or "").strip()
    if not pid:
        raise ValueError("pair_capture_dir 须提供 pair_id")
    base = root or ROOT
    return base / "knowledge" / "captures" / pid


def load_pair_job_json(path: Path) -> dict[str, Any]:
    """读单帧归档 job JSON（含 result/panel_probe）。"""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"归档不存在: {p}")
    import json

    data = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"归档须为 object: {p}")
    return data


def load_craft_pair_jobs(
    pair_id: str,
    *,
    root: Path | None = None,
    closed_path: Path | None = None,
    open_path: Path | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """加载製作关↔开两帧归档。"""
    if closed_path is not None and open_path is not None:
        return load_pair_job_json(closed_path), load_pair_job_json(open_path)
    cap = pair_capture_dir(pair_id, root=root)
    stems = _PAIR_ARCHIVE_STEMS["craft"]
    closed_p = cap / f"{stems['craft_closed']}.json"
    open_p = cap / f"{stems['craft_open']}.json"
    missing = [str(x) for x in (closed_p, open_p) if not x.is_file()]
    if missing:
        raise FileNotFoundError(
            f"製作成对归档不全 pair_id={pair_id!r}；缺: {', '.join(missing)}"
        )
    return load_pair_job_json(closed_p), load_pair_job_json(open_p)


def validate_craft_pair_jobs(
    closed_job: dict[str, Any],
    open_job: dict[str, Any],
) -> dict[str, Any]:
    """校验制作开关的原生采证。"""
    from mm_assist.safety.autofarm_gates import assess_craft_pair_captures

    return assess_craft_pair_captures(closed_job, open_job)


def validate_sample_pair(
    pair_kind: str,
    *,
    pair_id: str | None = None,
    root: Path | None = None,
    closed_path: Path | None = None,
    open_path: Path | None = None,
) -> dict[str, Any]:
    """校验成对采证归档。"""
    kind = str(pair_kind or "").strip().lower()
    if kind not in _PAIR_ARCHIVE_STEMS:
        raise ValueError(
            f"validate_sample_pair 未知 pair_kind={pair_kind!r}；"
            f"已知 {sorted(_PAIR_ARCHIVE_STEMS)}"
        )
    pid = str(pair_id or "").strip() or None
    if not pid and (closed_path is None or open_path is None):
        raise ValueError("validate_sample_pair 须提供 pair_id 或 closed_path+open_path")

    out: dict[str, Any] = {
        "ok": False,
        "pair_kind": kind,
        "pair_id": pid,
        "error": None,
    }
    try:
        if kind == "craft":
            closed_job, open_job = load_craft_pair_jobs(
                pid or "",
                root=root,
                closed_path=closed_path,
                open_path=open_path,
            )
            assess = validate_craft_pair_jobs(closed_job, open_job)
            out.update(
                {
                    "ok": True,
                    "pair_id": pid
                    or str(
                        (closed_job.get("args") or {}).get("pair_id")
                        or (open_job.get("args") or {}).get("pair_id")
                        or ""
                    ).strip()
                    or None,
                    "closed_job_id": closed_job.get("id"),
                    "open_job_id": open_job.get("id"),
                    "assess": assess,
                    "pair_ok": bool(assess.get("pair_ok")),
                    "enough": False,
                    "fail_tags": list(assess.get("fail_tags") or []),
                    "open_signal": assess.get("open_signal"),
                }
            )
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}:{exc}"
    return out


def format_validate_pair_report(result: dict[str, Any]) -> str:
    """人话短表（stdout；完整 JSON 用 --json）。"""
    lines = [
        "# validate-pair",
        f"pair_kind={result.get('pair_kind')} pair_id={result.get('pair_id')}",
    ]
    if result.get("error"):
        lines.append(f"error: {result['error']}")
        return "\n".join(lines) + "\n"
    assess = result.get("assess") if isinstance(result.get("assess"), dict) else {}
    lines.extend(
        [
            f"pair_ok={result.get('pair_ok')} enough=False",
            f"menu_flip={assess.get('menu_flip')}",
            f"craft_open: closed={(assess.get('closed_signal') or {}).get('open')} "
            f"open={(assess.get('open_signal') or {}).get('open')}",
        ]
    )
    sig = assess.get("open_signal") if isinstance(assess.get("open_signal"), dict) else {}
    if sig:
        lines.append(
            f"open_signal: source={sig.get('source')} trusted={sig.get('trusted')}"
        )
    tags = result.get("fail_tags") or []
    if tags:
        lines.append("fail_tags: " + ", ".join(str(t) for t in tags))
    return "\n".join(lines) + "\n"
