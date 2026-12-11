from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class Inventory:
    def __init__(self, baseline):
        self.baseline = baseline
        self.report = {}

    def pytest_collection_finish(self, session):
        groups = defaultdict(list)
        for item in session.items:
            groups[item.nodeid.split('[')[0]].append(item)
        functions = []
        for name, items in sorted(groups.items()):
            marker = items[0].get_closest_marker('independent_dimensions')
            reason = str(marker.args[0]).strip() if marker and marker.args else ''
            count = len(items)
            functions.append(dict(function=name, items=count, dimensions_reason=reason,
                expansion_warning=count > 10 and not reason,
                new_expansion=count > max(10, self.baseline.get(name, 0)) and not reason))
        self.report = dict(summary=dict(functions=len(functions), items=len(session.items),
            files=len({str(item.path) for item in session.items}),
            expansion_warnings=sum(f['expansion_warning'] for f in functions),
            new_expansion_warnings=sum(f['new_expansion'] for f in functions)), functions=functions)


def main():
    parser = argparse.ArgumentParser(description='按测试函数登记语义核对单位，展开项只作计数与软告警')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    baseline = {}
    if args.baseline:
        baseline = {f['function']: f['items'] for f in json.loads(args.baseline.read_text('utf8'))['functions']}
    inventory = Inventory(baseline)
    result = pytest.main(['--collect-only', '-q', str(ROOT / 'tests')], plugins=[inventory])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(inventory.report, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(json.dumps(inventory.report.get('summary', {}), ensure_ascii=False))
    return int(result)


if __name__ == '__main__':
    raise SystemExit(main())
