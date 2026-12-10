from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]
Status = Literal['released', 'hidden', 'quest_only', 'feature_pending']
OutputKind = Literal['consumable', 'fake_item', 'equipment', 'tool', 'mixed']


@dataclass(frozen=True)
class CatalogRecipe:
    sheet_id: int
    name: str
    status: Status
    facility: str
    facility_level: int
    ingredients: str
    output: str
    skill_level: int | None = None
    base_exp: int | None = None
    alternate_source_name: str | None = None
    output_kind: OutputKind = 'consumable'


def integer(value: object, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f'invalid integer: {value!r}')
    return value


def items(rows: list[dict]) -> str:
    return '；'.join(f"{row['name']}×{integer(row['amount'], minimum=1)}" for row in rows)


def craft_status(row: dict, as_of_ms: int) -> Status:
    display = row['display_type']
    if display not in {'Show', 'Hide', 'Quest'}:
        raise ValueError(f'unknown display type: {display}')
    if display == 'Quest':
        return 'quest_only'
    schedule = row['schedule']
    start, end = integer(schedule['start_unix_ms']), integer(schedule['end_unix_ms'])
    if end <= start:
        raise ValueError('invalid availability interval')
    active = start <= integer(as_of_ms) < end
    return 'released' if (display == 'Show' and integer(row['feature_switch']) == 0
                          and integer(row['facility_level'], minimum=1) <= 4 and active) else 'hidden'


def craft_output(row: dict) -> tuple[str, OutputKind]:
    consumables, fake = row['consumable_results'], row['fake_item_results']
    if consumables or fake:
        kind: OutputKind = 'mixed' if consumables and fake else 'consumable' if consumables else 'fake_item'
        return items([*consumables, *fake]), kind
    if row.get('equipment_result_id') is not None:
        integer(row['equipment_result_id'], minimum=1)
        return '1件裝備／工具', 'equipment'
    if row.get('equipment_tool_result_id') is not None:
        integer(row['equipment_tool_result_id'], minimum=1)
        return '1件裝備／工具', 'tool'
    raise ValueError('recipe has no registered result')


def process_status(row: dict) -> Status:
    if row['display_type'] == 'Hide':
        return 'hidden'
    if row['display_type'] != 'Show':
        raise ValueError(f"unknown process display type: {row['display_type']}")
    feature = integer(row['feature_switch'])
    if feature == 1471658456:
        return 'released'
    if feature == 460269496:
        return 'feature_pending'
    raise ValueError(f'unknown process feature switch: {feature}')


def load_catalog(kind: str, root: Path = ROOT) -> tuple[dict, list[CatalogRecipe]]:
    name = 'craft_recipes.json' if kind == 'craft' else 'altering_process_catalog.json'
    raw = json.loads((root / 'knowledge/items' / name).read_text(encoding='utf-8'))
    result = []
    if kind == 'craft':
        for row in raw['recipes']:
            status = craft_status(row, raw['as_of_unix_ms'])
            if status != row['tw_status']:
                raise ValueError(f"craft status mismatch: {row['sheet_id']}")
            output, output_kind = craft_output(row)
            result.append(CatalogRecipe(integer(row['sheet_id'], minimum=1), row['display_name'], status,
                row['living_skill'], integer(row['facility_level'], minimum=1), items(row['ingredients']), output,
                integer(row['recipe_unlock_skill_level']), integer(row['exp_gained']), output_kind=output_kind))
    elif kind == 'process':
        index = json.loads((root / 'knowledge/life_loop/process_db_index.json').read_text(encoding='utf-8'))
        names = {row['altering_sheet_id']: row['display_name'] for row in index['entries']}
        primary = {integer(row['altering_sheet_id'], minimum=1): row for row in raw['recipes']}
        if len(primary) != len(raw['recipes']):
            raise ValueError('duplicate process sheet')
        for facility, rows in raw['by_facility'].items():
            for row in rows:
                sheet = integer(row['altering_sheet_id'], minimum=1)
                if any(row.get(key) != value for key, value in primary[sheet].items()
                       if key not in {'display_name', 'result_name'}):
                    raise ValueError(f'process projection mismatch: {sheet}')
                if row['display_name'] != names[sheet]:
                    raise ValueError(f'process name/index mismatch: {sheet}')
                status = process_status(row)
                if status != row['tw_status']:
                    raise ValueError(f'process status mismatch: {sheet}')
                result.append(CatalogRecipe(sheet, row['display_name'], status, facility,
                    integer(row['facility_lv'], minimum=1), items(row['ingredients']),
                    str(integer(row['result_amount'], minimum=1)),
                    alternate_source_name=primary[sheet]['display_name'] if primary[sheet]['display_name'] != row['display_name'] else None))
    else:
        raise ValueError(f'unknown catalog: {kind}')
    if len({row.sheet_id for row in result}) != len(result) or len(result) != raw['recipe_count']:
        raise ValueError('catalog sheet count mismatch')
    counts = Counter(row.status for row in result)
    for status in ('released', 'hidden', 'quest_only', 'feature_pending'):
        if counts[status] != raw.get(f'tw_{status}_count', 0):
            raise ValueError(f'catalog {status} count mismatch')
    return raw, result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('kind', choices=['craft', 'process'])
    parser.add_argument('--status', choices=['all', 'released', 'hidden', 'quest_only', 'feature_pending'], default='released')
    parser.add_argument('--name', default='')
    parser.add_argument('--root', type=Path, default=ROOT)
    args = parser.parse_args()
    raw, rows = load_catalog(args.kind, args.root)
    selected = [row for row in rows if (args.status == 'all' or row.status == args.status) and args.name in row.name]
    print(json.dumps({'source': raw['source'], 'as_of': raw.get('as_of', raw.get('rechecked_at', raw['observed_at'])),
        'counts': dict(Counter(row.status for row in rows)), 'recipes': [asdict(row) for row in selected]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
