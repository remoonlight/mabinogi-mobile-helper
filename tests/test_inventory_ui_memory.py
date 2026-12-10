import struct

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers import inventory_ui as mod
from mm_assist.memory.readers.item_card_ui import _item_names

NATIVE_TABS = mod._tabs


class SyntheticInventoryMemory:
    def __init__(self):
        self.data = bytearray(4 * 1024 * 1024)
        self.next = 0x10000
        self.layouts = {}

    def alloc(self, size=1024):
        address = self.next
        self.next += size
        return address

    def put(self, address, fmt, *values):
        struct.pack_into(fmt, self.data, address, *values)

    def cstr(self, text):
        address = self.alloc()
        self.data[address:address+len(text.encode())+1] = text.encode() + b'\0'
        return address

    def obj(self, kind, fields=None):
        fields = fields or {}
        key = kind, tuple(fields)
        if key not in self.layouts:
            klass = self.alloc(); table = self.alloc()
            offsets = {name: 0x20 + i * 8 for i, name in enumerate(fields)}
            self.put(klass + 0x10, '<Q', self.cstr(kind))
            self.put(klass + 0x120, '<H', len(fields)); self.put(klass + 0x80, '<Q', table)
            for i, (name, offset) in enumerate(offsets.items()):
                self.put(table + 32*i, '<QQQiI', self.cstr(name), 0, klass, offset, 0)
            self.layouts[key] = klass, offsets
        klass, offsets = self.layouts[key]
        obj = self.alloc(); self.put(obj, '<Q', klass)
        for name, value in fields.items():
            self.put(obj + offsets[name], '<f' if isinstance(value, float) else '<Q', value)
        return obj, {name: obj+offset for name, offset in offsets.items()}

    def array(self, values):
        array = self.alloc()
        self.put(array + 0x18, '<Q', len(values))
        for i, value in enumerate(values):
            self.put(array + 0x20 + 8*i, '<Q', value)
        return array

    def dictionary(self, pairs):
        element_class = self.alloc(); layout = self.alloc()
        for i, (name, offset) in enumerate((('hashCode',16), ('next',20), ('key',24), ('value',32))):
            self.put(layout + 32*i, '<QQQiI', self.cstr(name), 0, element_class, offset, 0)
        self.put(element_class+0x120, '<H', 4); self.put(element_class+0x80, '<Q', layout)
        array_class = self.alloc()
        self.put(array_class+0x40, '<Q', element_class); self.put(array_class+0x100, '<i', 24)
        array = self.alloc(max(1024, 32 + 24 * len(pairs))); self.put(array, '<Q', array_class); self.put(array+0x18, '<Q', len(pairs))
        for i, (key, value) in enumerate(pairs):
            self.put(array+0x20+24*i, '<iiQQ', i, -1, key, value)
        return self.obj('Dictionary`2', {'_count': len(pairs), '_entries': array})[0]

    def string(self, text):
        obj, _ = self.obj('String')
        self.put(obj+0x10, '<i', len(text))
        self.data[obj+0x14:obj+0x14+len(text)*2] = text.encode('utf-16-le')
        return obj

    def read(self, handle, address, size):
        return bytes(self.data[address:address+size])


@pytest.fixture
def memory(monkeypatch):
    m = SyntheticInventoryMemory(); refs = {}
    def obj(kind, **fields):
        address, layout = m.obj(kind, fields); refs[kind] = (address, layout)
        return address
    off = mod.load_config()['offsets']
    native = m.alloc(); m.put(native + off['NativeBehaviour.active'], '<B', 1)
    graphic = obj('NonDrawingGraphic')
    rect = obj('RectTransform'); viewport = obj('RectTransform'); canvas = obj('Canvas')
    m.put(graphic+0x10, '<Q', native)
    m.put(graphic+off['Graphic.m_RaycastTarget'], '<B', 1)
    m.put(graphic+off['Graphic.m_RectTransform'], '<Q', rect)
    m.put(graphic+off['Graphic.m_Canvas'], '<Q', canvas)
    raw = obj('ButtonSlot', RaycastTarget=graphic, currentState=1)
    slot = obj('UISlot`1'); m.put(slot+0x28, '<Q', raw)
    ray = obj('UISlot`1'); m.put(ray+0x28, '<Q', graphic)
    button = obj('ButtonControl', uiSlot=slot, enabled=1, interactable=1,
                 canExecuteNullable=0, **{'<RaycastTarget>k__BackingField': ray})
    base = obj('BaseItemIconData', **{'<DisplayName>k__BackingField': m.string('煤炭'), '<Count>k__BackingField': 2})
    sheet, = [sheet for sheet, name in _item_names()[0].items() if name == '煤炭']
    item_id = obj('ItemCollectionConsumableStackKeyItemId', **{'<ConsumableStackKey>k__BackingField': sheet})
    data = obj('InventoryItemIconData', **{'<BaseItemIconData>k__BackingField': base, '<IsInvalidated>k__BackingField': 0,
                                         '<ItemId>k__BackingField': item_id})
    model = obj('CollectionModelElement`1', isDirty=0, **{'<CurrentData>k__BackingField': data})
    proxy = obj('CollectionItemProxy`1', modelElement=model, **{'<IsDestroyed>k__BackingField': 0})
    proxies = obj('List`1', _size=1, _items=m.array([proxy]), _version=1)
    control = obj('InventoryItemIconControl', data=data, buttonControl=button)
    wrapper = obj('CollectionItemControlWrapper', control=control)
    mapping = obj('Entry', ControlWrapper=wrapper)
    table = obj('CollectionControlModelToControlTable', table=m.dictionary([(model,mapping)]))
    entry = obj('CollectionControlAlignmentModuleCollectionEntry', modelToControlTable=table)
    key = obj('CollectionControlItemElementCollection')
    alignment = obj('CollectionControlItemAlignmentModule', needDataUpdate=0, needLayoutUpdate=0,
                    collectionEntries=m.dictionary([(key,entry)]))
    area = obj('UnityCollectionControlLayoutArea', viewportTransform=viewport)
    collection = obj('CollectionControl', alignmentModule=alignment, layoutArea=area)
    scroll = obj('InventoryScrollListControl', isOpened=1, proxies=proxies, collectionControl=collection,
                 **{'<IsScrollEnabled>k__BackingField': 1})
    panel = obj('MinimizablePanelControl', **{'<State>k__BackingField': 2, '<NormalizedPanelPosition>k__BackingField': 1.})
    footer_native = m.alloc(); m.put(footer_native + off['NativeBehaviour.active'], '<B', 1)
    footer_graphic, _ = m.obj('NonDrawingGraphic')
    footer_rect, _ = m.obj('RectTransform')
    m.put(footer_graphic + 0x10, '<Q', footer_native)
    m.put(footer_graphic + off['Graphic.m_RaycastTarget'], '<B', 1)
    m.put(footer_graphic + off['Graphic.m_RectTransform'], '<Q', footer_rect)
    m.put(footer_graphic + off['Graphic.m_Canvas'], '<Q', canvas)
    footer_raw, footer_fields = m.obj('ButtonSlot', {'RaycastTarget': footer_graphic, 'currentState': 1})
    footer_slot, _ = m.obj('UISlot`1'); m.put(footer_slot + 0x28, '<Q', footer_raw)
    footer_ray, _ = m.obj('UISlot`1'); m.put(footer_ray + 0x28, '<Q', footer_graphic)
    footer_button, _ = m.obj('ButtonControl', {'uiSlot': footer_slot, 'enabled': 1, 'interactable': 1,
        'canExecuteNullable': 0, '<RaycastTarget>k__BackingField': footer_ray})
    weight_slot, _ = m.obj('InventoryWeightIndicatorSlot', {'<WasteButton>k__BackingField': footer_slot})
    weight = obj('InventoryWeightIndicatorControl', wasteButton=footer_button, uiSlot=weight_slot)
    refs['FooterButtonSlot'] = footer_raw, footer_fields
    refs['FooterNative'] = footer_native, {}
    m.footer_rect = [80, 1000, 500, 40]
    ui = obj('InventoryPanelUI', minimizablePanelControl=panel, inventoryScrollListControl=scroll,
             inventoryWeightIndicatorControl=weight,
             **{'<IsClosed>k__BackingField': 0})
    component = obj('EquipmentInventoryModularUIComponent', **{'<IsActive>k__BackingField': 1})
    model_component = obj('InventoryPanelUIComponent', isInitialized=1, pauseInventoryRefresh=0,
                          **{'<CurrentMainCategory>k__BackingField': 3})
    instance = obj('EquipmentInventoryUIInstance', component=component, inventoryPanelUI=ui, inventoryPanelUIComponent=model_component)
    player = obj('UIStackingPlayer'); m.put(player+0x28, '<Q', instance)
    players = obj('MMList`1'); m.put(players+0x10, '<Q', m.array([player])); m.put(players+0x1c, '<i', 1)
    stacking = obj('UIStackingService'); m.put(stacking+0x18, '<Q', players)
    api = m.alloc(); static = m.alloc(); m.put(api+0xb8, '<Q', static); m.put(static+0x50, '<Q', stacking)
    monkeypatch.setattr(process, 'read_mem', m.read)
    monkeypatch.setattr(mod, 'resolve_klass', lambda *a: api)
    monkeypatch.setattr(mod, '_tabs', lambda *a: {})
    monkeypatch.setattr(mod, 'overlay_rect', lambda snap, transform, *a, **k:
                        m.footer_rect if transform == footer_rect else
                        [80,100,500,800] if transform == viewport else [100,200,80,40])
    return m, refs


def test_synthetic_inventory_memory_binds_current_models_and_controls(memory):
    result = mod.read_inventory(1,1,1,1920,1440, budget_s=2)
    assert result['models'] == ['煤炭'] and result['visible_indices'] == [0]
    assert result['buttons']['煤炭']['usable'] and result['buttons']['煤炭']['rect'] == [100,200,80,40]
    assert result['category'] == 3 and result['scroll_enabled']


@pytest.mark.parametrize('disabled', [False, True])
def test_inventory_footer_occlusion_keeps_target_for_scrolling_but_never_clickable(memory, disabled):
    m, refs = memory
    m.footer_rect = [80, 220, 500, 80]
    if disabled:
        m.put(refs['FooterButtonSlot'][1]['currentState'], '<i', 4)
    result = mod.read_inventory(1,1,1,1920,1440,budget_s=2)
    assert result['models'] == ['煤炭'] and result['scroll_enabled']
    assert result['viewport'] == [80,100,500,120]
    assert '煤炭' not in result['buttons'] and not result['visible_indices'] and not result['positions']


def test_unreadable_inventory_footer_does_not_publish_items(memory):
    m, refs = memory
    m.put(refs['InventoryWeightIndicatorControl'][1]['wasteButton'], '<Q', 0)
    assert mod.read_inventory(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('kind,field,value', [
    ('InventoryPanelUI','<IsClosed>k__BackingField',1),
    ('InventoryPanelUIComponent','pauseInventoryRefresh',1),
    ('CollectionModelElement`1','isDirty',1),
    ('CollectionControlItemAlignmentModule','needLayoutUpdate',1),
    ('InventoryItemIconControl','data',0),
    ('MinimizablePanelControl','<State>k__BackingField',1)])
def test_pending_or_foreign_inventory_memory_does_not_publish(memory, kind, field, value):
    m, refs = memory
    m.put(refs[kind][1][field], '<Q', value)
    assert mod.read_inventory(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('position', [0., .5, 1.])
def test_shown_inventory_uses_active_controls_at_current_panel_position(memory, position):
    m, refs = memory
    m.put(refs['MinimizablePanelControl'][1]['<NormalizedPanelPosition>k__BackingField'], '<f', position)
    m.put(refs['InventoryScrollListControl'][1]['isOpened'], '<B', 0)
    result = mod.read_inventory(1,1,1,1920,1440,budget_s=2)
    assert result['buttons']['煤炭']['rect'] == [100,200,80,40]


def test_closed_scroll_without_current_visible_controls_stays_unknown(memory, monkeypatch):
    m, refs = memory
    m.put(refs['InventoryScrollListControl'][1]['isOpened'], '<B', 0)
    monkeypatch.setattr(mod, '_graphic_hit', lambda *a, **k: None)
    assert mod.read_inventory(1,1,1,1920,1440,budget_s=2) is None


@pytest.mark.parametrize('position', [-.1, 1.1, float('nan')])
def test_invalid_panel_position_stays_unknown(memory, position):
    m, refs = memory
    m.put(refs['MinimizablePanelControl'][1]['<NormalizedPanelPosition>k__BackingField'], '<f', position)
    assert mod.read_inventory(1,1,1,1920,1440,budget_s=2) is None


def test_inventory_dictionary_can_exceed_default_skill_bound_without_changing_default(memory):
    import time
    from mm_assist.memory.readers.living_skill_ui import _Objects
    from mm_assist.memory.process import MemorySnapshot
    m, _ = memory
    pairs = [(0x10000 + i, 0x20000 + i) for i in range(271)]
    dictionary = m.dictionary(pairs)
    o = _Objects(MemorySnapshot(1, deadline=time.perf_counter() + 2))
    with pytest.raises(ValueError, match='dictionary bound'):
        o.dictionary(dictionary)
    assert o.dictionary(dictionary, max_entries=4096) == pairs
    with pytest.raises(ValueError, match='dictionary bound'):
        o.dictionary(dictionary, max_entries=4097)


@pytest.mark.parametrize('kind,field,value', [('ButtonSlot','currentState',4), ('ButtonControl','enabled',0),
                                           ('ButtonControl','interactable',0)])
def test_native_inventory_disabled_button_cannot_be_used(memory, kind, field, value):
    m, refs = memory
    m.put(refs[kind][1][field], '<Q', value)
    result = mod.read_inventory(1,1,1,1920,1440,budget_s=2)
    assert not result['buttons']['煤炭']['usable']


def test_synthetic_native_tabs_bind_actual_caption_state_and_geometry(memory):
    from mm_assist.memory.readers.living_skill_ui import _Objects
    m, refs = memory
    text, _ = m.obj('UIText'); native = m.alloc()
    m.put(native+0x39, '<B', 1); m.put(text+0x10, '<Q', native); m.put(text+0xe0, '<Q', m.string('道具'))
    element, _ = m.obj('ButtonColorGroupElement', {'TargetGraphic': text})
    colors, _ = m.obj('ButtonColorGroup', {'Elements': m.array([element])})
    graphic = refs['NonDrawingGraphic'][0]
    raw, fields = m.obj('ButtonSlot', {'RaycastTarget': graphic, 'currentState': 1, 'ColorGroups': m.array([colors])})
    group, _ = m.obj('StaticCategoryGroupSlot', {'<CategoryGroup>k__BackingField': m.array([raw])})
    slot, _ = m.obj('InventoryCategoryUISlot', {'<StaticCategoryGroupSlot>k__BackingField': group})
    category, _ = m.obj('InventoryCategoryUIControl', {'uiSlot': slot})
    ui, _ = m.obj('InventoryPanelUI', {'inventoryCategoryUIControl': category})
    def read():
        o = _Objects(process.MemorySnapshot(1, deadline=float('inf'), reader=m.read))
        return NATIVE_TABS(o, ui, 1920, 1440)
    assert read()['分页:道具']['rect'] == [100,200,80,40]
    m.put(fields['currentState'], '<i', 4)
    assert not read()['分页:道具']['usable']
    m.put(text+0xe0, '<Q', m.string('裝備'))
    assert read() == {}


def test_inventory_item_name_must_match_its_consumable_sheet(memory):
    m, refs = memory
    m.put(refs['ItemCollectionConsumableStackKeyItemId'][1]['<ConsumableStackKey>k__BackingField'], '<i', -1)
    result = mod.read_inventory(1,1,1,1920,1440,budget_s=2)
    assert '煤炭' not in result['buttons']
