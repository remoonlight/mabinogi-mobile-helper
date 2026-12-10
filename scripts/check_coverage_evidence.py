from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def validate_rva(data: dict) -> None:
    if data['kind'] != 'historical_typeinfo_diff' or data['current_offsets'] is not False:
        raise ValueError('historical diff is not an offset registration')
    seen = set()
    for row in data['typeinfo']:
        key = row['config'], row['type_name']
        if key in seen:
            raise ValueError('duplicate TypeInfo record')
        seen.add(key)
        old, candidates = row['old_rva'], row['new_candidates']
        if any(type(value) is not int or value <= 0 for value in [old, *candidates]):
            raise ValueError('invalid RVA')
        if len(candidates) != len(set(candidates)):
            raise ValueError('duplicate RVA candidate')
        expected = 'MISSING' if not candidates else 'AMBIGUOUS' if len(candidates) > 1 else 'SAME' if candidates[0] == old else 'CHANGED'
        if expected != row['status']:
            raise ValueError('RVA status/candidates mismatch')
    if dict(Counter(row['status'] for row in data['typeinfo'])) != data['summary']:
        raise ValueError('RVA summary mismatch')
    ambiguous = {(row['config'], row['type_name']) for row in data['typeinfo'] if row['status'] == 'AMBIGUOUS'}
    if {(row['config'], row['type_name']) for row in data['ambiguities']} != ambiguous:
        raise ValueError('missing ambiguity provenance')
    if any(not row['candidate_types'] for row in data['ambiguities']):
        raise ValueError('empty ambiguity provenance')
    if any(row['verified_new_rva'] is not None for row in data['method_rvas_not_reverified']):
        raise ValueError('unverified method cannot be silently registered')


def validate(data: dict) -> None:
    if data['status'] != 'historical_partial_observation' or data['not_input_authorization'] is not True:
        raise ValueError('coverage evidence cannot authorize input')
    seen = set()
    numeric = [*data['totals'].values()]
    numeric.extend(row['count'] for row in data['controls'])
    numeric.extend(row[key] for row in data['skill_lists'] for key in ('models', 'visible_boxes'))
    numeric.extend(row['count'] for row in data['ocr_fallbacks'])
    if any(type(value) is not int or value < 0 for value in numeric):
        raise ValueError('observation counts must be nonnegative integers')
    for row in data['controls']:
        if row['kind'] not in {'button', 'anchor'} or row['count'] != len(row['controls']):
            raise ValueError('control count or kind mismatch')
        for name in row['controls']:
            key = (row['page'], name)
            if key in seen:
                raise ValueError('duplicate control observation')
            seen.add(key)
    totals = data['totals']
    for kind in ('button', 'anchor'):
        if sum(row['count'] for row in data['controls'] if row['kind'] == kind) != totals[kind + 's']:
            raise ValueError('control total mismatch')
    if len({row['skill'] for row in data['skill_lists']}) != len(data['skill_lists']):
        raise ValueError('duplicate skill observation')
    for key in ('models', 'visible_boxes'):
        if sum(row[key] for row in data['skill_lists']) != totals[key]:
            raise ValueError('skill observation total mismatch')
    seen_items = set()
    for row in data['ocr_fallbacks']:
        if row['count'] != len(row['items']):
            raise ValueError('OCR item count mismatch')
        for name in row['items']:
            key = (row['skill'], name)
            if key in seen_items:
                raise ValueError('duplicate OCR fallback')
            seen_items.add(key)
    if len(seen_items) != totals['ocr_fallbacks']:
        raise ValueError('OCR fallback total mismatch')


if __name__ == '__main__':
    validate(json.loads((ROOT / 'knowledge/ui/reports/mmml_coverage_20261206.json').read_text(encoding='utf-8')))
    print('coverage evidence: PASS')
