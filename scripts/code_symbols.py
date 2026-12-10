from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Symbol:
    name: str
    path: str
    line: int
    end_line: int
    kind: str


def parse_symbols(source: str, path: str) -> list[Symbol]:
    found: list[Symbol] = []

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.scope: list[str] = []

        def definition(self, node, kind: str) -> None:
            self.scope.append(node.name)
            found.append(Symbol('.'.join(self.scope), path, node.lineno, node.end_lineno, kind))
            self.generic_visit(node)
            self.scope.pop()

        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            self.definition(node, 'class')

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            self.definition(node, 'function')

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            self.definition(node, 'async_function')

    Visitor().visit(ast.parse(source, filename=path))
    return found


def find_symbols(root: Path, queries: list[str]) -> list[Symbol]:
    found = []
    for path in sorted((root / 'src/mm_assist').rglob('*.py')):
        rel = path.relative_to(root).as_posix()
        for symbol in parse_symbols(path.read_text(encoding='utf-8-sig'), rel):
            if any(query.casefold() in f'{symbol.name} {rel}'.casefold() for query in queries):
                found.append(symbol)
    return found


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('query', nargs='+')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    found = find_symbols(args.root, args.query)
    print(json.dumps([asdict(symbol) for symbol in found], ensure_ascii=False, indent=2))
    return not bool(found)


if __name__ == '__main__':
    raise SystemExit(main())
