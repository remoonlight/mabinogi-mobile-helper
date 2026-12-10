import pytest

from mm_assist.memory import process
from mm_assist.memory.il2cpp import parse_int
from mm_assist.memory.readers.button_hits import load_config
from mm_assist.memory.readers.facility_ui import _config
from test_ingredient_guide_native import model, read_model


@pytest.mark.parametrize('field', ['render', 'visibility'])
def test_shared_snapshot_rejects_child_bytes_changed_after_first_observation(model, monkeypatch, field):
    window = model.source['view']['window']
    if field == 'render':
        target = window + parse_int(_config()['offsets']['Window.closing'])
        value = 1
    else:
        o = model.o
        ui = o.link(window, 'RootUI', 'MMMLWindowUI')
        obj = o.link(ui, '<RootObject>k__BackingField', 'UIGameObject')
        game = o.link(obj, 'gameObject', 'GameObject')
        offsets = load_config()['offsets']
        target = o.ptr(game + offsets['UnityObject.m_CachedPtr']) + offsets['GameObject.activeInHierarchy']
        value = 0
    seen = 0
    def read(handle, address, size):
        nonlocal seen
        data = model.read(handle, address, size)
        if data is not None and address <= target < address + size:
            seen += 1
            if seen > 1:
                data = bytearray(data)
                data[target - address] = value
                return bytes(data)
        return data
    monkeypatch.setattr(process, 'read_mem', read)
    diagnostics = {}
    assert read_model(model, diagnostics=diagnostics) is None
    assert seen >= 2
    assert diagnostics['error'].startswith('changed:') or diagnostics['error'] == 'ingredient guide visibility'
