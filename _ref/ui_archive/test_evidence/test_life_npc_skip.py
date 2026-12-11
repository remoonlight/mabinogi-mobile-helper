from pathlib import Path
from native_geometry import fixture_sha256, recorded_geometry
import json

ROOT = Path(__file__).resolve().parents[3]


def frame(name, folder='repair'):
    return recorded_geometry(ROOT / 'tests/fixtures' / folder / name)

def test_recorded_frame_manifest_preserves_source_bytes_and_client_geometry():
    manifest = json.loads((ROOT/'tests/fixtures/repair/life_skip_20261017.json').read_text(encoding='utf-8'))
    for spec in manifest['frames']:
        assert fixture_sha256(ROOT/spec['fixture']) == spec['sha256']
        image = frame(Path(spec['fixture']).name)
        assert [image.shape[1], image.shape[0]] == spec['client_size']
