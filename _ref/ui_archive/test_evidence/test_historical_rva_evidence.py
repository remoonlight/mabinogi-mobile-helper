from copy import deepcopy
from pathlib import Path
import json
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[3]
CHECK = runpy.run_path(str(ROOT / 'scripts/check_coverage_evidence.py'))


def evidence():
    return json.loads((ROOT / 'knowledge/ui/reports/il2cpp_rva_gap_20260910.json').read_text(encoding='utf-8'))


def test_every_historical_rva_row_matches_its_status_and_preserves_ambiguity():
    data = evidence()
    CHECK['validate_rva'](data)
    assert len(data['typeinfo']) == 147
    assert data['summary'] == {'AMBIGUOUS': 13, 'CHANGED': 132, 'MISSING': 2}


@pytest.mark.parametrize('mutation', ['promote', 'collapse', 'missing', 'method'])
def test_old_diff_cannot_silently_become_unambiguous_current_offsets(mutation):
    data = deepcopy(evidence())
    if mutation == 'promote':
        data['current_offsets'] = True
    elif mutation == 'collapse':
        data['typeinfo'][0]['new_candidates'] = data['typeinfo'][0]['new_candidates'][:1]
    elif mutation == 'missing':
        data['ambiguities'].pop()
    else:
        data['method_rvas_not_reverified'][0]['verified_new_rva'] = 123
    with pytest.raises(ValueError):
        CHECK['validate_rva'](data)
