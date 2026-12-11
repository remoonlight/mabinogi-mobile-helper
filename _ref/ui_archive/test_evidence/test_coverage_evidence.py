from copy import deepcopy
from pathlib import Path
import json
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[3]
CHECK = runpy.run_path(str(ROOT / 'scripts/check_coverage_evidence.py'))


def evidence():
    return json.loads((ROOT / 'knowledge/ui/reports/mmml_coverage_20261206.json').read_text(encoding='utf-8'))


def test_retained_partial_observations_have_consistent_per_item_totals():
    CHECK['validate'](evidence())


@pytest.mark.parametrize('mutation', ['authorization', 'duplicate', 'total', 'ocr', 'number_type'])
def test_coverage_drift_does_not_silently_change_scope(mutation):
    data = deepcopy(evidence())
    if mutation == 'authorization':
        data['not_input_authorization'] = False
    elif mutation == 'duplicate':
        data['controls'][0]['controls'][1] = data['controls'][0]['controls'][0]
    elif mutation == 'total':
        data['totals']['models'] += 1
    elif mutation == 'number_type':
        next(row for row in data['controls'] if row['count'] == 1)['count'] = True
    else:
        data['ocr_fallbacks'][0]['items'].append('额外目标')
    with pytest.raises(ValueError):
        CHECK['validate'](data)
