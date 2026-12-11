from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[3]


def test_current_close_evidence_preserves_declared_field_path_and_visible_geometry():
    path = (ROOT/'tests') / 'fixtures/prefab_controls/inventory_close_20261207.json'
    fact = json.loads(path.read_text('utf8'))
    assert fact['valid'] and fact['hit']['present'] and fact['hit']['usable']
    assert fact['field_path'][-2:] == ['EquipmentPanelUISlot.<CloseButton>k__BackingField', 'UISlot`1.raw@0x28']
    x, y, w, h = fact['hit']['rect']
    assert (round(x + w / 2), round(y + h / 2)) == (1862, 58)
