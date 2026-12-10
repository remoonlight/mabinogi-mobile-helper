from pathlib import Path
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[1]
POLICY = runpy.run_path(str(ROOT / 'scripts/check_agent_policy.py'))


def test_repository_policy():
    assert POLICY['check'](ROOT) == []


@pytest.mark.parametrize('source', [
    'kernel32.OpenProcess(0x1fffff, False, pid)',
    'kernel32.OpenProcess(0x410 | 0x20, False, pid)',
    'kernel32.OpenProcess(access, False, pid)',
    'kernel32.OpenProcess(True, False, pid)',
    'kernel32.OpenProcess(0, False, pid)',
    'from win32api import OpenProcess as acquire\nacquire(0x20, False, pid)',
    'open_process = kernel32.OpenProcess\nopen_process(0x20, False, pid)',
    'getattr(kernel32, "OpenProcess")(0x20, False, pid)',
    'kernel32.WriteProcessMemory(handle, addr, data, size, count)',
    'from ctypes import WriteProcessMemory as write\nwrite(handle, addr, data)',
    'getattr(kernel32, "CreateRemoteThread")(handle)',
    'user32.SendInput(1, data, size)',
])
def test_unsafe_memory_mutations_are_rejected(source):
    assert POLICY['memory_violations'](source)


@pytest.mark.parametrize('source', [
    'kernel32.OpenProcess(0x410, False, pid)',
    'win32api.OpenProcess(0x1000, False, pid)',
    'READ = 0x10\nQUERY = 0x400\nkernel32.OpenProcess(READ | QUERY, False, pid)',
    'READ: int = 0x10\nQUERY: int = 0x400\nkernel32.OpenProcess(READ | QUERY, False, pid)',
    'from win32api import OpenProcess as acquire\nacquire(0x10, False, pid)',
    'kernel32.OpenProcess(dwDesiredAccess=0x410, bInheritHandle=False, dwProcessId=pid)',
    'kernel32.ReadProcessMemory(handle, addr, data, size, count)',
    'message = "WriteProcessMemory is forbidden"',
])
def test_readonly_memory_access_is_accepted(source):
    assert POLICY['memory_violations'](source) == []


def test_instruction_limits_fail_on_one_long_line(tmp_path):
    (tmp_path / 'AGENTS.md').write_text('文' * 1400, encoding='utf-8')
    assert any('bytes' in problem for problem in POLICY['check'](tmp_path))


def test_instruction_limits_include_frontmatter_and_blank_lines(tmp_path):
    (tmp_path / 'AGENTS.md').write_text('rule\n', encoding='utf-8')
    rules = tmp_path / '.cursor/rules'
    rules.mkdir(parents=True)
    (rules / 'extra.mdc').write_text('---\n' + '\n' * 148, encoding='utf-8')
    assert any('150 lines' in problem for problem in POLICY['check'](tmp_path))


@pytest.mark.parametrize('source', [
    'ACCESS = 0x20\nkernel32.OpenProcess(ACCESS, False, pid)\nACCESS = 0x10',
    'ACCESS = 0x10\ndef open_target(ACCESS):\n return kernel32.OpenProcess(ACCESS, False, 1)',
    'ACCESS = 0x10\nfor ACCESS in masks:\n kernel32.OpenProcess(ACCESS, False, pid)',
    'acquire = kernel32.OpenProcess\nacquire(0x20, False, pid)\nacquire = helper',
    'from kernel32 import WriteProcessMemory as write\nwrite(handle)\nwrite = helper',
])
def test_rebinding_or_scope_shadowing_cannot_hide_unsafe_memory_access(source):
    assert POLICY['memory_violations'](source)
