from __future__ import annotations

import argparse
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import re
import shlex
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from mm_assist.cli import build_parser


def check_command(command: str) -> None:
    command = re.sub(r'<[^>]+>', '1', command)
    args = shlex.split(command, posix=False)
    parser = build_parser()
    try:
        with redirect_stdout(StringIO()):
            namespace, rest = parser.parse_known_args(args)
    except SystemExit as exc:
        if exc.code == 0:
            return
        raise
    if namespace.cmd == 'spawn-hidden':
        if rest[:1] == ['--']:
            rest = rest[1:]
        if not rest:
            raise ValueError('spawn-hidden requires a wrapped command')
        parser.parse_args(rest)
    elif rest:
        raise ValueError(f'unknown arguments: {rest}')


def check_file(path: Path) -> list[str]:
    errors = []
    fenced = False
    for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if line.strip().startswith('```'):
            fenced = not fenced
            continue
        match = re.match(r'\s*python(?:\.exe)?\s+-m\s+mm_assist\s+(.+)', line)
        if not fenced or not match:
            continue
        try:
            check_command(match.group(1))
        except (SystemExit, ValueError) as exc:
            errors.append(f'{path}:{line_no}: invalid command: {exc}')
    return errors


def markdown_anchors(text: str) -> set[str]:
    found = set()
    counts = {}
    fenced = False
    for line in text.splitlines():
        if line.strip().startswith('```'):
            fenced = not fenced
            continue
        match = re.match(r'^#{1,6}\s+(.+)', line)
        if fenced or not match:
            continue
        slug = re.sub(r'[^\w\-\s]', '', match.group(1).strip().casefold())
        slug = re.sub(r'\s+', '-', slug)
        number = counts.get(slug, 0)
        counts[slug] = number + 1
        found.add(slug + (f'-{number}' if number else ''))
    return found


def check_anchors(root: Path) -> list[str]:
    files = [*root.glob('*.md')]
    for directory in ('docs', 'knowledge', '.cursor'):
        files.extend((root / directory).rglob('*.md'))
        files.extend((root / directory).rglob('*.mdc'))
    errors = []
    cache = {}
    for path in files:
        fenced = False
        for line_no, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            if line.strip().startswith('```'):
                fenced = not fenced
                continue
            if fenced:
                continue
            for target in re.findall(r'\[[^\]]*\]\(([^)]+)\)', line):
                target = unquote(target.strip().strip('<>'))
                if '#' not in target or '://' in target or target.startswith('mailto:'):
                    continue
                filename, fragment = target.split('#', 1)
                dest = (path.parent / filename).resolve() if filename else path.resolve()
                if not fragment or not dest.is_relative_to(root.resolve()) or dest.suffix.lower() not in {'.md', '.mdc'} or not dest.is_file():
                    continue
                if dest not in cache:
                    cache[dest] = markdown_anchors(dest.read_text(encoding='utf-8'))
                if fragment not in cache[dest]:
                    errors.append(f'{path.relative_to(root)}:{line_no}: missing heading {target}')
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='*', type=Path, default=[ROOT / name for name in ('README.md', 'docs/RUNTIME.md', 'docs/TESTING.md')])
    args = parser.parse_args()
    errors = [problem for path in args.files for problem in check_file(path)] + check_anchors(ROOT)
    print('\n'.join(errors) if errors else 'documented commands: PASS')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
