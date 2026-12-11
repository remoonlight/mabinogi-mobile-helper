from pathlib import Path

from mm_assist.config import ROOT
from mm_assist import knowledge_paths as kp


def test_knowledge_paths_exist():
    missing = []
    for name, val in vars(kp).items():
        if not isinstance(val, Path) or name != name.upper():
            continue
        if not val.exists():
            missing.append(f"{name}: {val.relative_to(ROOT)}")
    assert missing == []
