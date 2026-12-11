from pathlib import Path
from native_geometry import fixture_sha256
import json

ROOT = Path(__file__).resolve().parents[3]


def test_registered_failure_frames_are_exact_originals():
    manifest = json.loads((ROOT / 'tests/fixtures/process_stance/repair_map_empty_ocr_20261011.json').read_text('utf-8'))
    for row in manifest['frames']:
        assert fixture_sha256(ROOT / row['fixture']) == row['sha256']
