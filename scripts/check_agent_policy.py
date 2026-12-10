from __future__ import annotations

import argparse
import ast
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
READ_ACCESS = 0x0010 | 0x0400 | 0x1000
FORBIDDEN_MEMORY_APIS = frozenset({
    'WriteProcessMemory', 'NtWriteVirtualMemory', 'ZwWriteVirtualMemory',
    'VirtualAllocEx', 'VirtualProtectEx', 'CreateRemoteThread',
    'CreateRemoteThreadEx', 'NtCreateThreadEx', 'SendInput',
    'mouse_event', 'keybd_event',
})


def _number(node: ast.AST, constants: dict[str, int]) -> int:
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name) and node.id in constants:
        return constants[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitOr, ast.BitAnd)):
        left, right = _number(node.left, constants), _number(node.right, constants)
        return left | right if isinstance(node.op, ast.BitOr) else left & right
    raise ValueError('access mask is not statically known')


def memory_violations(text: str, path: str = '<source>') -> list[str]:
    tree = ast.parse(text, filename=path)
    constants: dict[str, int] = {}
    aliases: dict[str, str] = {}
    problems: list[str] = []
    nodes = list(ast.walk(tree))
    writes = Counter(node.id for node in nodes if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store))
    writes.update(node.arg for node in nodes if isinstance(node, ast.arg))
    protected = FORBIDDEN_MEMORY_APIS | {'OpenProcess'}

    def bind_alias(name: str, value: str) -> None:
        if value in protected or aliases.get(name) not in protected:
            aliases[name] = value

    def symbol(node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return aliases.get(node.id, node.id)
        if isinstance(node, ast.Attribute):
            return node.attr
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == 'getattr' and len(node.args) >= 2
                and isinstance(node.args[1], ast.Constant)
                and isinstance(node.args[1].value, str)):
            return node.args[1].value
        return ''

    for node in nodes:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                bind_alias(alias.asname or alias.name, alias.name)
                if alias.name in FORBIDDEN_MEMORY_APIS:
                    problems.append(f'{path}:{node.lineno}: forbidden memory-layer API {alias.name}')
        if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    try:
                        if writes[target.id] != 1:
                            raise ValueError('ambiguous or shadowed access constant')
                        constants[target.id] = _number(node.value, constants)
                    except ValueError:
                        constants.pop(target.id, None)
                    value = symbol(node.value)
                    if value:
                        bind_alias(target.id, value)

    for node in ast.walk(tree):
        name = symbol(node)
        if name in FORBIDDEN_MEMORY_APIS:
            problems.append(f'{path}:{node.lineno}: forbidden memory-layer API {name}')
        if not isinstance(node, ast.Call) or symbol(node.func) != 'OpenProcess':
            continue
        mask_node = node.args[0] if node.args else next(
            (kw.value for kw in node.keywords if kw.arg in {'dwDesiredAccess', 'DesiredAccess'}), None,
        )
        try:
            mask = _number(mask_node, constants)
            if mask <= 0 or mask & ~READ_ACCESS:
                raise ValueError(f'non-readonly access mask {mask:#x}')
        except ValueError as exc:
            problems.append(f'{path}:{node.lineno}: {exc}')
    return sorted(set(problems))


def check(root: Path) -> list[str]:
    problems: list[str] = []
    instructions = [root / 'AGENTS.md', *sorted((root / '.cursor/rules').glob('*.mdc'))]
    if not instructions[0].is_file():
        problems.append('AGENTS.md is missing')
    present = [p for p in instructions if p.is_file()]
    if sum(len(p.read_text(encoding='utf-8-sig').splitlines()) for p in present) >= 150:
        problems.append('root instructions and cursor rules must total fewer than 150 lines')
    if sum(p.stat().st_size for p in present) > 4096:
        problems.append('automatic instructions exceed 4096 UTF-8 bytes')
    for path in sorted((root / 'src/mm_assist/memory').rglob('*.py')):
        try:
            problems.extend(memory_violations(path.read_text(encoding='utf-8-sig'), path.relative_to(root).as_posix()))
        except SyntaxError as exc:
            problems.append(f'{path.relative_to(root)}:{exc.lineno}: invalid Python')
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    problems = check(args.root)
    print('\n'.join(problems) if problems else 'agent policy: PASS')
    return bool(problems)


if __name__ == '__main__':
    raise SystemExit(main())
