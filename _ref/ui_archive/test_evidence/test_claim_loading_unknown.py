from pathlib import Path
from native_geometry import fixture_sha256
import json

ROOT = Path(__file__).resolve().parents[3]


RAW = ROOT/'tests/fixtures/life_faults_20261025/loading_to_bangor_claim.png'

def test_loading_fixture_preserves_the_original_frame():
    meta = json.loads(RAW.with_suffix('.json').read_text('utf-8'))
    assert fixture_sha256(RAW) == meta['source_sha256']
    assert meta['major_action_issued'] is False and meta['input_requests'] == 7
