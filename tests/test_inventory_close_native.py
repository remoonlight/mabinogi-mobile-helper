import json
import struct
from pathlib import Path

from mm_assist.life_plan.game_stop import ClientGeometry
import pytest

from mm_assist.life_execute import ui_nav
from mm_assist.memory import process
from mm_assist.memory.readers import inventory_ui as mod
from test_inventory_ui_memory import memory


@pytest.fixture
def close_memory(memory, monkeypatch):
    m, refs = memory
    off = mod.load_config()['offsets']
    native = m.alloc()
    m.put(native + off['NativeBehaviour.active'], '<B', 1)
    graphic, _ = m.obj('NonDrawingGraphic')
    transform, _ = m.obj('RectTransform')
    m.put(graphic + 0x10, '<Q', native)
    m.put(graphic + off['Graphic.m_RaycastTarget'], '<B', 1)
    m.put(graphic + off['Graphic.m_RectTransform'], '<Q', transform)
    m.put(graphic + off['Graphic.m_Canvas'], '<Q', refs['Canvas'][0])
    raw, raw_fields = m.obj('ButtonSlot', {'RaycastTarget': graphic, 'currentState': 1})
    wrapper, _ = m.obj('UISlot`1')
    m.put(wrapper + 0x28, '<Q', raw)
    slot, slot_fields = m.obj('EquipmentPanelUISlot', {'<CloseButton>k__BackingField': wrapper})
    panel, _ = m.obj('EquipmentPanelUI', {'uiSlot': slot})
    fields = {k: struct.unpack('<Q', m.read(1, a, 8))[0]
              for k, a in refs['EquipmentInventoryUIInstance'][1].items()}
    fields['equipmentPanelUI'] = panel
    instance, _ = m.obj('EquipmentInventoryUIInstance', fields)
    m.put(refs['UIStackingPlayer'][0] + 0x28, '<Q', instance)
    original_rect = mod.overlay_rect
    monkeypatch.setattr(mod, 'overlay_rect', lambda snapshot, ptr, *a, **kw:
        [1824, 20, 76, 76] if ptr == transform else original_rect(snapshot, ptr, *a, **kw))
    return m, {'raw': raw, 'state': raw_fields['currentState'], 'wrapper': wrapper,
               'slot_field': slot_fields['<CloseButton>k__BackingField'], 'native': native}


@pytest.mark.parametrize('width,height,expected', [(1920, 1440, (1862, 58)), (960, 720, (931, 29))])
def test_inventory_close_is_published_and_native_edge_uses_current_geometry(close_memory, monkeypatch, width, height, expected):
    view = mod.read_inventory(1, 1, 1, 1920, 1440, budget_s=2)
    assert view['buttons']['關閉']['usable']
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('close image fallback'))
    edge = {'id': 'inventory_close_main_hud', 'from': 'inventory', 'to': 'main_hud'}
    assert ui_nav.locate_edge(edge, ClientGeometry((height, width)),
        memory_view=view, native_only=True) == expected


@pytest.mark.parametrize('fault', ['disabled', 'inactive', 'wrong_slot'])
def test_inventory_close_failure_keeps_items_but_never_authorizes_close(close_memory, monkeypatch, fault):
    m, refs = close_memory
    if fault == 'disabled':
        m.put(refs['state'], '<i', 4)
    elif fault == 'inactive':
        m.put(refs['native'] + mod.load_config()['offsets']['NativeBehaviour.active'], '<B', 0)
    else:
        foreign, _ = m.obj('ButtonControl')
        m.put(refs['slot_field'], '<Q', foreign)
    view = mod.read_inventory(1, 1, 1, 1920, 1440, budget_s=2)
    assert view['buttons']['煤炭']['usable']
    monkeypatch.setattr(ui_nav, '_match', lambda *a, **k: pytest.fail('unverified close fallback'))
    edge = {'id': 'inventory_close_main_hud', 'from': 'inventory', 'to': 'main_hud'}
    assert ui_nav.locate_edge(edge, ClientGeometry((1440, 1920)),
        memory_view=view, native_only=True) is None


def test_inventory_close_changed_slot_invalidates_whole_snapshot(close_memory, monkeypatch):
    m, refs = close_memory
    count = 0
    def read(handle, address, size):
        nonlocal count
        target = refs['wrapper'] + 0x28
        if address <= target and target + 8 <= address + size:
            count += 1
            if count > 1:
                data = bytearray(m.read(handle, address, size))
                struct.pack_into('<Q', data, target - address, refs['raw'] + 8)
                return bytes(data)
        return m.read(handle, address, size)
    monkeypatch.setattr(process, 'read_mem', read)
    assert mod.read_inventory(1, 1, 1, 1920, 1440, budget_s=2) is None


def test_current_close_evidence_preserves_declared_field_path_and_visible_geometry():
    path = Path(__file__).parent / 'fixtures/prefab_controls/inventory_close_20261207.json'
    fact = json.loads(path.read_text('utf8'))
    assert fact['valid'] and fact['hit']['present'] and fact['hit']['usable']
    assert fact['field_path'][-2:] == ['EquipmentPanelUISlot.<CloseButton>k__BackingField', 'UISlot`1.raw@0x28']
    x, y, w, h = fact['hit']['rect']
    assert (round(x + w / 2), round(y + h / 2)) == (1862, 58)
