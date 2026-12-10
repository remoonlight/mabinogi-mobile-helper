from __future__ import annotations

import json
from pathlib import Path

from mm_assist.memory.readers.scene import load_config as load_scene_config
from mm_assist.memory.il2cpp import parse_int
from mm_assist.knowledge_paths import UI_PRIORITY_JSON

PRIORITY_REL = UI_PRIORITY_JSON


def default_priority_path(knowledge_root: Path | None = None) -> Path:
    if knowledge_root is None:
        return Path.cwd() / PRIORITY_REL
    return Path(knowledge_root) / "ui" / "config" / "il2cpp_ui_priority.json"


def load_priority(path: Path | None = None) -> dict[str, int]:
    p = path or default_priority_path()
    out: dict[str, int] = {}
    if p.is_file():
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
        for k, v in (raw.get("typeinfo_rva") or {}).items():
            out[k] = parse_int(v)
    scene = load_scene_config()
    for k, v in scene["typeinfo_rva"].items():
        out.setdefault(k, int(v))
    return out
