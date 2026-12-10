from copy import deepcopy
from pathlib import Path
import json
import runpy

import pytest

ROOT = Path(__file__).resolve().parents[1]
CATALOG = runpy.run_path(str(ROOT / 'scripts/recipe_catalog.py'))


@pytest.mark.parametrize('kind,count', [('craft', 847), ('process', 88)])
def test_every_source_recipe_has_one_validated_projection(kind, count):
    raw, rows = CATALOG['load_catalog'](kind, ROOT)
    assert len(rows) == len({row.sheet_id for row in rows}) == raw['recipe_count'] == count
    assert all(row.ingredients and row.name for row in rows)


def test_visibility_feature_schedule_and_facility_are_independent_gates():
    row = {'display_type': 'Show', 'feature_switch': 0, 'facility_level': 4,
           'schedule': {'start_unix_ms': 1000, 'end_unix_ms': 2000}}
    assert CATALOG['craft_status'](row, 1000) == 'released'
    assert CATALOG['craft_status'](row, 999) == 'hidden'
    assert CATALOG['craft_status'](row, 2000) == 'hidden'
    for key, value in [('display_type', 'Hide'), ('display_type', 'Quest'),
                       ('feature_switch', 1), ('facility_level', 5)]:
        assert CATALOG['craft_status']({**row, key: value}, 1500) != 'released'
    with pytest.raises(ValueError):
        CATALOG['craft_status']({**row, 'display_type': 'unknown'}, 1500)


def test_unverified_feature_switch_cannot_be_promoted_to_released():
    assert CATALOG['process_status']({'display_type': 'Show', 'feature_switch': 460269496}) == 'feature_pending'
    with pytest.raises(ValueError):
        CATALOG['process_status']({'display_type': 'Show', 'feature_switch': 123})


def test_mismatched_projection_or_status_is_rejected(tmp_path):
    src = ROOT / 'knowledge/items/altering_process_catalog.json'
    data = json.loads(src.read_text(encoding='utf-8'))
    target = tmp_path / 'knowledge/items/altering_process_catalog.json'
    target.parent.mkdir(parents=True)
    index = tmp_path / 'knowledge/life_loop/process_db_index.json'
    index.parent.mkdir(parents=True)
    index.write_bytes((ROOT / 'knowledge/life_loop/process_db_index.json').read_bytes())
    for mutation in ('ingredient', 'status', 'duplicate'):
        bad = deepcopy(data)
        if mutation == 'ingredient':
            bad['by_facility']['metal'][0]['ingredients'][0]['amount'] += 1
        elif mutation == 'status':
            bad['by_facility']['metal'][0]['tw_status'] = 'hidden'
        else:
            bad['recipes'].append(deepcopy(bad['recipes'][0]))
        target.write_text(json.dumps(bad), encoding='utf-8')
        with pytest.raises(ValueError):
            CATALOG['load_catalog']('process', tmp_path)


def test_conflicting_historical_name_is_exposed_instead_of_rewritten():
    _, rows = CATALOG['load_catalog']('process', ROOT)
    row = next(row for row in rows if row.sheet_id == 972233435)
    assert row.name == '麵' and row.alternate_source_name == '棉'


def test_quest_placeholder_result_does_not_become_an_equipment_claim():
    _, rows = CATALOG['load_catalog']('craft', ROOT)
    fake = [row for row in rows if row.output_kind == 'fake_item']
    assert len(fake) == 22
    assert all(row.status == 'quest_only' and '未解析' in row.output for row in fake)
    with pytest.raises(ValueError):
        CATALOG['craft_output']({'consumable_results': [], 'fake_item_results': []})


def test_boolean_is_not_a_feature_switch_number():
    row = {'display_type': 'Show', 'feature_switch': False, 'facility_level': 4,
           'schedule': {'start_unix_ms': 0, 'end_unix_ms': 2000}}
    with pytest.raises(ValueError):
        CATALOG['craft_status'](row, 1000)
