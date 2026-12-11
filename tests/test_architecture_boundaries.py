from __future__ import annotations

import ast
import tomllib
from pathlib import Path

from mm_assist.config import ROOT
from mm_assist.knowledge_paths import FRAME_JSON, SCENE_JSON, TRANSITION_GRAPH_JSON
from mm_assist.memory.process import PROCESS_QUERY_INFORMATION, PROCESS_VM_READ
from mm_assist.cli import ALLOWED_CMDS

SRC = ROOT / "src" / "mm_assist"
FORBIDDEN_IMPORTS = {
    "mm_assist.map_atlas",
    "mm_assist.runtime",
    "mm_assist.intent_hud",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def test_no_forbidden_modules():
    hits: list[str] = []
    for path in SRC.rglob("*.py"):
        mods = _imports(path)
        bad = mods & FORBIDDEN_IMPORTS
        if bad:
            hits.append(f"{path.relative_to(ROOT)}: {sorted(bad)}")
    assert hits == []


def test_ocr_backend_retired():
    from mm_assist.perception import ocr
    from mm_assist.nav import map_atlas

    assert not hasattr(ocr, 'ocr_image') and not hasattr(ocr, '_engine')
    assert not hasattr(map_atlas, 'ocr_image')
    dependencies = tomllib.loads((ROOT / 'pyproject.toml').read_text('utf8'))['project']['dependencies']
    assert not any('rapidocr' in item.lower() for item in dependencies)
    for path in SRC.rglob('*.py'):
        assert not any(name.startswith(('rapidocr', 'onnxruntime')) for name in _imports(path))


def _visual_dependencies(source):
    hits = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == 'mm_assist.platform.match':
            hits.extend(alias.name for alias in node.names if alias.name in {'match_template', '*'})
        if isinstance(node, ast.Call):
            name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, 'attr', '')
            if name in {'match_template', 'ocr_image', '_match'}:
                hits.append(name)
            if name == 'getattr' and len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                if node.args[1].value in {'match_template', 'ocr_image'}:
                    hits.append(node.args[1].value)
    return hits


def test_native_production_has_no_image_or_ocr_dependency():
    hits = {str(path.relative_to(ROOT)): found for path in SRC.rglob('*.py')
            if (found := _visual_dependencies(path.read_text('utf8')))}
    assert hits == {}


def test_visual_dependency_guard_catches_import_alias_and_call():
    assert _visual_dependencies('from mm_assist.platform.match import match_template as probe')
    assert _visual_dependencies('match.match_template(frame)')
    assert _visual_dependencies('ocr_image(frame)')
    assert _visual_dependencies("getattr(match, 'match_template')(frame)")
    assert not _visual_dependencies('from mm_assist.platform.match import MatchHit')


def test_openprocess_is_readonly():
    write = 0x0008 | 0x0020
    assert PROCESS_VM_READ == 0x0010
    assert PROCESS_QUERY_INFORMATION == 0x0400
    assert (PROCESS_VM_READ | PROCESS_QUERY_INFORMATION) & write == 0


def test_cli_surface_is_readonly():
    assert "watch" in ALLOWED_CMDS
    assert "capture" in ALLOWED_CMDS
    assert "benchmark" in ALLOWED_CMDS
    forbidden = {"gather", "craft", "map-goto", "map-town-click", "probe-backend"}
    assert not (forbidden & set(ALLOWED_CMDS))


def test_knowledge_runtime_files_exist():
    assert SCENE_JSON.is_file()
    assert FRAME_JSON.is_file()
    assert TRANSITION_GRAPH_JSON.is_file()
