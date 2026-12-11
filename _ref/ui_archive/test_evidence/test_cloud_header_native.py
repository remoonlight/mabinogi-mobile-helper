from pathlib import Path
from native_geometry import fixture_sha256
import json

ROOT = Path(__file__).resolve().parents[3]


def test_current_cloud_capture_preserves_original_and_independent_binding():
    from mm_assist.config import ROOT
    row=json.loads(((ROOT/'tests')/'fixtures/map_memory/cloud_current_20261207.json').read_text('utf-8'))
    assert fixture_sha256(ROOT/row['original_frame'])==row['original_sha256']
    assert row['before']['process_identity']==row['after']['process_identity']
    assert row['game_pid']==row['before']['process_identity']['pid']
    assert row['before']['map_identity']==row['after']['map_identity']
    assert row['before']['map_view']==row['after']['map_view']==row['active_map_view']
    assert row['active_map_view']['map_type']==2 and row['active_map_view']['resource_name']=='CloudWilderness'
    assert row['active_map_view']['titles']['town']=='雲海曠野'
    assert row['caption_confirmed'] and row['memory_fields'] and row['game_input_sent']==0
