from pathlib import Path
from native_geometry import fixture_sha256
import json

ROOT = Path(__file__).resolve().parents[3]


FOLDER=(ROOT/'tests')/'fixtures/mmml_controls'

def test_registered_historical_make_and_recipe_provenance():
    for name in ('hub_make','firefly_recipe'):
        data=json.loads((FOLDER/(name+'.json')).read_text('utf8'));origin=data['origin']
        source=FOLDER.parents[2]/origin['path']
        assert origin['kind']=='historical_readonly_capture_not_current_live'
        assert fixture_sha256(source)==origin['sha256']
        actual=json.loads(source.read_text('utf8'));data.pop('origin')
        assert data==actual
