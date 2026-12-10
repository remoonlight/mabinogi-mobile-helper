"""主界面入口目录。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mm_assist.config import ROOT
from mm_assist.knowledge_paths import HUD_ENTRY_JSON

CATALOG_REL = HUD_ENTRY_JSON
ENTRY_KINDS = frozenset({"page_entry", "state_control", "observe_only"})


def catalog_path(*, root: Path | None = None) -> Path:
    return (root or ROOT) / CATALOG_REL


def load_main_hud_catalog(*, root: Path | None = None) -> dict[str, Any]:
    data = json.loads(catalog_path(root=root).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("main_hud_entry_capture 须为 object")
    validate_main_hud_catalog(data)
    return data


def validate_main_hud_catalog(data: dict[str, Any]) -> None:
    if str(data.get("schema") or "") != "main_hud_entry_capture.v1":
        raise ValueError("未知 schema")
    src = data.get("source")
    if not isinstance(src, dict) or str(src.get("id")) != "main_hud":
        raise ValueError("source 须为 main_hud")
    entries = data.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("entries 须为非空 list")
    seen: set[str] = set()
    for item in entries:
        if not isinstance(item, dict):
            raise ValueError("entry 须为 object")
        eid = str(item.get("id") or "").strip()
        if not eid:
            raise ValueError("entry 缺 id")
        if eid in seen:
            raise ValueError(f"重复 entry={eid!r}")
        seen.add(eid)
        kind = str(item.get("kind") or "")
        if kind not in ENTRY_KINDS:
            raise ValueError(f"entry {eid} 未知 kind={kind!r}")
        locator = item.get("locator")
        if not isinstance(locator, dict):
            raise ValueError(f"entry {eid} 缺 locator")
        detector = str(locator.get("detector") or "")
        if detector not in {"template", "stop_shape"}:
            raise ValueError(f"entry {eid} 未知 locator.detector={detector!r}")
        maturity = str(locator.get("maturity") or "")
        if maturity not in {"calibration", "accepted"}:
            raise ValueError(f"entry {eid} 未知 locator.maturity={maturity!r}")
        if detector == "template" and not str(locator.get("template") or "").strip():
            raise ValueError(f"entry {eid} template locator 缺 template")
        if detector == "template" and maturity == "accepted":
            template_path = Path(str(locator["template"]))
            if not template_path.is_absolute():
                template_path = ROOT / template_path
            if not template_path.is_file():
                raise ValueError(
                    f"entry {eid} accepted template 不存在: {template_path}"
                )
        tgt = item.get("target")
        if not isinstance(tgt, dict) or not tgt.get("signals"):
            raise ValueError(f"entry {eid} 缺 target.signals")
        if kind == "page_entry" and not str(item.get("edge_id") or "").strip():
            raise ValueError(f"page_entry {eid} 缺 edge_id")
    required = {"menu", "bag", "avatar", "craft", "map", "combat", "stop"}
    missing = required - seen
    if missing:
        raise ValueError(f"缺入口 {sorted(missing)}")


def entry_by_id(catalog: dict[str, Any], entry_id: str) -> dict[str, Any]:
    eid = str(entry_id or "").strip()
    for item in catalog.get("entries") or []:
        if isinstance(item, dict) and str(item.get("id")) == eid:
            return item
    raise KeyError(f"未知入口={eid!r}")
