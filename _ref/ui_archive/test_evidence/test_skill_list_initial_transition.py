from pathlib import Path
from native_geometry import fixture_sha256
import json

ROOT = Path(__file__).resolve().parents[3]


FIXTURE = ROOT / 'tests/fixtures/life_faults_20261025/herb_initial_transition.png'

def test_fixture_is_the_unmodified_failure_frame():
    meta = json.loads(FIXTURE.with_suffix('.json').read_text('utf-8'))
    assert fixture_sha256(FIXTURE) == meta['source_sha256']
    assert meta['major_action_issued'] is False and meta['list_drags_issued'] == 0
