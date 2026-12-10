from pathlib import Path
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[1]
CHECK = runpy.run_path(str(ROOT / 'scripts/check_doc_commands.py'))


def test_current_operator_examples_parse_without_execution():
    assert [problem for name in ('README.md', 'docs/RUNTIME.md', 'docs/TESTING.md')
            for problem in CHECK['check_file'](ROOT / name)] == []


@pytest.mark.parametrize('command', [
    'transition-accept ui', 'watch --intervl 0.5',
    'spawn-hidden -- watch --intervl 0.5', 'spawn-hidden --',
])
def test_stale_example_or_wrapped_option_is_rejected(command):
    with pytest.raises((ValueError, SystemExit)):
        CHECK['check_command'](command)


def test_historical_inline_example_is_not_executable_documentation(tmp_path):
    path = tmp_path / 'history.md'
    path.write_text('旧 `python -m mm_assist gather` 已移除。\n', encoding='utf-8')
    assert CHECK['check_file'](path) == []


@pytest.mark.parametrize('command', ['--help', 'capture --help', 'memory-audit --help'])
def test_successful_help_is_a_valid_offline_example(command, capsys):
    CHECK['check_command'](command)
    assert capsys.readouterr().out == ''


def test_renamed_heading_and_duplicate_unicode_anchors_are_checked(tmp_path):
    target = tmp_path / 'target.md'
    target.write_text('# 页面（REQ_TEST）\n# 页面（REQ_TEST）\n', encoding='utf-8')
    source = tmp_path / 'README.md'
    source.write_text('[正常](target.md#页面req_test)\n[重名](target.md#页面req_test-1)\n', encoding='utf-8')
    assert CHECK['check_anchors'](tmp_path) == []
    target.write_text('# 改名\n', encoding='utf-8')
    assert len(CHECK['check_anchors'](tmp_path)) == 2


def test_repo_heading_references_are_current():
    assert CHECK['check_anchors'](ROOT) == []
