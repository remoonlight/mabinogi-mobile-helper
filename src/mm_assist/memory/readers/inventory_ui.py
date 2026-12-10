import math
import struct
import time

from mm_assist.memory.il2cpp import resolve_klass
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.button_hits import geometry_offsets, load_config, overlay_rect
from mm_assist.memory.readers.living_skill_ui import _Objects, _ui_instances


def _graphic_hit(o, raw, width, height, *, control=None):
    off = geometry_offsets(o.snapshot)
    graphic = o.link(raw, 'RaycastTarget')
    if not graphic or not o.flag(o.ptr(graphic + 0x10) + off['NativeBehaviour.active']):
        return None
    if not o.flag(graphic + off['Graphic.m_RaycastTarget']):
        return None
    transform = o.typed(o.ptr(graphic + off['Graphic.m_RectTransform']) or
                        o.ptr(graphic + off['UIBehaviour.rectTransformCached']), 'RectTransform')
    canvas = o.typed(o.ptr(graphic + off['Graphic.m_Canvas']), 'Canvas')
    box = overlay_rect(o.snapshot, transform, canvas, width, height, offsets=off)
    if box is None:
        return None
    state = o.integer(o.field(raw, 'currentState'))
    usable = state in (1, 2, 7, 8)
    if control:
        slot = o.link(control, 'uiSlot', 'UISlot`1')
        if o.ptr(slot + 0x28) != raw or o.ptr(o.link(control, '<RaycastTarget>k__BackingField') + 0x28) != graphic:
            raise ValueError('inventory button binding')
        usable &= o.flag(o.field(control, 'enabled')) and o.flag(o.field(control, 'interactable'))
        execute = o.field(control, 'canExecuteNullable')
        if o.flag(execute):
            usable &= o.flag(execute + 1)
    return {'present': True, 'usable': usable, 'rect': box,
            'control': control or raw, 'graphic': graphic, 'canvas': canvas}


def _tabs(o, ui, width, height):
    category = o.link(ui, 'inventoryCategoryUIControl', 'InventoryCategoryUIControl')
    slot = o.link(category, 'uiSlot', 'InventoryCategoryUISlot')
    group = o.link(slot, '<StaticCategoryGroupSlot>k__BackingField', 'StaticCategoryGroupSlot')
    array = o.link(group, '<CategoryGroup>k__BackingField')
    count = o.integer(array + 0x18)
    if not 1 <= count <= 16:
        raise ValueError('inventory tabs bound')
    result = {}
    for index in range(count):
        raw = o.typed(o.ptr(array + 0x20 + index * 8), 'ButtonSlot')
        groups = o.link(raw, 'ColorGroups')
        size = o.integer(groups + 0x18)
        if not 1 <= size <= 16:
            raise ValueError('inventory tab color groups')
        texts = {}
        for i in range(size):
            color = o.typed(o.ptr(groups + 0x20 + i * 8), 'ButtonColorGroup')
            elements = o.link(color, 'Elements')
            length = o.integer(elements + 0x18)
            if not 0 <= length <= 32:
                raise ValueError('inventory tab color elements')
            for j in range(length):
                element = o.typed(o.ptr(elements + 0x20 + j * 8), 'ButtonColorGroupElement')
                target = o.link(element, 'TargetGraphic')
                if target and o.name(target) == 'UIText' and o.flag(o.ptr(target + 0x10) + 0x39):
                    texts[target] = o.text(o.ptr(target + 0xe0))
        labels = list(texts.values())
        for label in ('道具', '全部'):
            if labels.count(label) == 1:
                key = '分页:' + label
                if key in result:
                    raise ValueError('duplicate inventory tab')
                hit = _graphic_hit(o, raw, width, height)
                if hit:
                    result[key] = hit
    return result


def _close_button(o, instance, width, height):
    try:
        panel = o.link(instance, 'equipmentPanelUI', 'EquipmentPanelUI')
        slot = o.link(panel, 'uiSlot', 'EquipmentPanelUISlot')
        wrapper = o.link(slot, '<CloseButton>k__BackingField', 'UISlot`1')
        raw = o.typed(o.ptr(wrapper + 0x28), 'ButtonSlot')
        hit = _graphic_hit(o, raw, width, height)
        return {'關閉': hit} if hit is not None else {}
    except (OSError, ValueError, KeyError, TypeError, struct.error):
        return {}


def _weight_button(o, ui, width, height):
    weight = o.link(ui, 'inventoryWeightIndicatorControl', 'InventoryWeightIndicatorControl')
    slot = o.link(weight, 'uiSlot', 'InventoryWeightIndicatorSlot')
    wrapper = o.link(slot, '<WasteButton>k__BackingField', 'UISlot`1')
    button = o.link(weight, 'wasteButton', 'ButtonControl')
    if o.link(button, 'uiSlot', 'UISlot`1') != wrapper:
        raise ValueError('inventory footer binding')
    raw = o.typed(o.ptr(wrapper + 0x28), 'ButtonSlot')
    return _graphic_hit(o, raw, width, height, control=button)


def read_inventory(handle, ga, uiapi_rva, width, height, *, budget_s=.18, diagnostics=None):
    snapshot = MemorySnapshot(handle, deadline=time.perf_counter() + budget_s)
    o = _Objects(snapshot)
    try:
        stacking, instances = _ui_instances(o, resolve_klass(handle, ga, uiapi_rva))
        if set(instances) != {'EquipmentInventoryUIInstance'}:
            raise ValueError('inventory parents')
        instance = instances['EquipmentInventoryUIInstance']
        component = o.link(instance, 'component', 'EquipmentInventoryModularUIComponent')
        if not o.flag(o.field(component, '<IsActive>k__BackingField')):
            raise ValueError('inventory inactive')
        ui = o.link(instance, 'inventoryPanelUI', 'InventoryPanelUI')
        if o.flag(o.field(ui, '<IsClosed>k__BackingField')):
            raise ValueError('inventory closed')
        panel = o.link(ui, 'minimizablePanelControl', 'MinimizablePanelControl')
        position = o.floating(o.field(panel, '<NormalizedPanelPosition>k__BackingField'))
        if (o.integer(o.field(panel, '<State>k__BackingField')) != 2
                or not math.isfinite(position) or not 0 <= position <= 1):
            raise ValueError('inventory panel moving')
        model = o.link(instance, 'inventoryPanelUIComponent', 'InventoryPanelUIComponent')
        if not o.flag(o.field(model, 'isInitialized')) or o.flag(o.field(model, 'pauseInventoryRefresh')):
            raise ValueError('inventory model pending')
        category = o.integer(o.field(model, '<CurrentMainCategory>k__BackingField'))
        scroll = o.link(ui, 'inventoryScrollListControl', 'InventoryScrollListControl')
        scroll_opened = o.flag(o.field(scroll, 'isOpened'))
        proxies = o.link(scroll, 'proxies', 'List`1')
        count = o.integer(o.field(proxies, '_size'))
        values = o.link(proxies, '_items')
        o.integer(o.field(proxies, '_version'))
        if not 0 <= count <= 4096 or o.integer(values + 0x18) < count:
            raise ValueError('inventory models bound')
        models = {}
        from mm_assist.memory.readers.item_card_ui import _item_names
        names, catalogs = _item_names()
        for index in range(count):
            proxy = o.typed(o.ptr(values + 0x20 + index * 8), 'CollectionItemProxy`1')
            if o.flag(o.field(proxy, '<IsDestroyed>k__BackingField')):
                raise ValueError('inventory destroyed proxy')
            element = o.link(proxy, 'modelElement', 'CollectionModelElement`1')
            if o.flag(o.field(element, 'isDirty')):
                raise ValueError('inventory dirty model')
            data = o.link(element, '<CurrentData>k__BackingField', 'InventoryItemIconData')
            base = o.link(data, '<BaseItemIconData>k__BackingField', 'BaseItemIconData')
            name = o.text(o.link(base, '<DisplayName>k__BackingField'))
            amount = struct.unpack('<q', o.raw(o.field(base, '<Count>k__BackingField'), 8))[0]
            item_id = o.link(data, '<ItemId>k__BackingField')
            sheet = None
            if o.name(item_id) == 'ItemCollectionConsumableStackKeyItemId':
                sheet = o.integer(o.field(item_id, '<ConsumableStackKey>k__BackingField'))
            elif o.name(item_id) == 'ItemCollectionConsumableSheetItemId':
                blueprint = o.link(item_id, '<Blueprint>k__BackingField', 'ConsumablePreviewBlueprint')
                sheet = o.integer(o.field(blueprint, '<SheetId>k__BackingField'))
            if element in models or not name:
                raise ValueError('inventory model identity')
            models[element] = (name, data, index, amount, sheet)
        collection = o.link(scroll, 'collectionControl', 'CollectionControl')
        alignment = o.link(collection, 'alignmentModule', 'CollectionControlItemAlignmentModule')
        if o.flag(o.field(alignment, 'needDataUpdate')) or o.flag(o.field(alignment, 'needLayoutUpdate')):
            raise ValueError('inventory layout dirty')
        area = o.link(collection, 'layoutArea', 'UnityCollectionControlLayoutArea')
        viewport = o.link(area, 'viewportTransform', 'RectTransform')
        footer = _weight_button(o, ui, width, height)
        buttons = _tabs(o, ui, width, height)
        buttons.update(_close_button(o, instance, width, height))
        positions = {}; visible = []; clip = None
        for key, entry in o.dictionary(o.link(alignment, 'collectionEntries')):
            o.typed(key, 'CollectionControlItemElementCollection')
            o.typed(entry, 'CollectionControlAlignmentModuleCollectionEntry')
            table = o.link(entry, 'modelToControlTable', 'CollectionControlModelToControlTable')
            for element, mapping in o.dictionary(o.link(table, 'table'), max_entries=4096):
                o.typed(mapping, 'Entry')
                wrapper = o.link(mapping, 'ControlWrapper', 'CollectionItemControlWrapper')
                control = o.link(wrapper, 'control', 'InventoryItemIconControl')
                name, data, index, amount, sheet = models[element]
                if o.link(control, 'data') != data:
                    raise ValueError('inventory row binding')
                button = o.link(control, 'buttonControl', 'ButtonControl')
                slot = o.link(button, 'uiSlot', 'UISlot`1')
                raw = o.typed(o.ptr(slot + 0x28), 'ButtonSlot')
                hit = _graphic_hit(o, raw, width, height, control=button)
                if hit is None:
                    continue
                current_clip = overlay_rect(snapshot, viewport, hit['canvas'], width, height)
                if current_clip is not None and footer is not None:
                    vx, vy, vw, vh = current_clip
                    fx, fy, fw, fh = footer['rect']
                    if max(vx, fx) < min(vx + vw, fx + fw) and max(vy, fy) < min(vy + vh, fy + fh):
                        if fy <= vy:
                            raise ValueError('inventory footer covers viewport')
                        current_clip = [vx, vy, vw, fy - vy]
                if current_clip is None or (clip is not None and clip != current_clip):
                    raise ValueError('inventory viewport')
                clip = current_clip
                x, y, w, h = hit['rect']; vx, vy, vw, vh = clip
                if x < vx or y < vy or x + w > vx + vw or y + h > vy + vh:
                    continue
                positions[str(element)] = [x, y, w, h]
                visible.append(index)
                if amount > 0 and names.get(sheet) == name and not o.flag(o.field(data, '<IsInvalidated>k__BackingField')):
                    buttons.setdefault(name, {**hit, 'element': element, 'item_sheet_id': sheet})
        scroll_enabled = o.flag(o.field(scroll, '<IsScrollEnabled>k__BackingField'))
        if not scroll_opened and not visible:
            raise ValueError('inventory scroll closed')
        if not snapshot.validate(diagnostics):
            return None
        return {'profile': 'inventory', 'src': 'unity_collection', 'screen_size': [width, height],
                'identity': [stacking, instance, ui, collection], 'category': category,
                'buttons': buttons, 'positions': positions, 'viewport': clip,
                'models': [name for name, data, index, amount, sheet in models.values()],
                'catalog_files': catalogs,
                'visible_indices': sorted(visible),
                'scroll_enabled': scroll_enabled}
    except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
        if diagnostics is not None:
            diagnostics['error'] = str(exc)
        return None
