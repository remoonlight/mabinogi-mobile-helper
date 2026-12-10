from pathlib import Path
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[1]
SYMBOLS = runpy.run_path(str(ROOT / 'scripts/code_symbols.py'))


def test_index_uses_current_source_without_importing_game_code(tmp_path):
    path = tmp_path / 'src/mm_assist/example.py'
    path.parent.mkdir(parents=True)
    path.write_text('raise RuntimeError("must not execute")\n\nclass Reader:\n    async def read(self):\n        return None\n', encoding='utf-8')
    result = SYMBOLS['find_symbols'](tmp_path, ['Reader.read'])
    assert [(s.name, s.path, s.line, s.end_line, s.kind) for s in result] == [
        ('Reader.read', 'src/mm_assist/example.py', 4, 5, 'async_function'),
    ]
    path.write_text('\n' + path.read_text(encoding='utf-8'), encoding='utf-8')
    assert SYMBOLS['find_symbols'](tmp_path, ['Reader.read'])[0].line == 5


def test_nested_and_duplicate_names_stay_distinct():
    result = SYMBOLS['parse_symbols']('class A:\n def read(self):\n  def inner(): pass\nclass B:\n def read(self): pass\n', 'reader.py')
    assert [s.name for s in result] == ['A', 'A.read', 'A.read.inner', 'B', 'B.read']


def test_invalid_source_is_not_silently_dropped():
    with pytest.raises(SyntaxError):
        SYMBOLS['parse_symbols']('def broken(', 'broken.py')


def test_hot_path_symbols_resolve_in_this_checkout():
    result = SYMBOLS['find_symbols'](ROOT, ['ensure_node', 'resolve_navigation', 'assert_protocol_ready'])
    names = {s.name for s in result}
    assert {'ensure_node', 'resolve_navigation', 'assert_protocol_ready'} <= names
    assert all((ROOT / s.path).read_text(encoding='utf-8').splitlines()[s.line - 1].lstrip().startswith(('def ', 'async def ', 'class ')) for s in result)
