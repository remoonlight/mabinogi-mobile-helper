from __future__ import annotations

import math
import struct
import time

from mm_assist.memory.process import MemorySnapshot, read_mem
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.life_tasks import _unique
from mm_assist.memory.readers.system_containers import current_entity_components

METADATA_SHA256 = 'a02b838050139e5982bc9a958ddee90c0869c9b021de1a39d9af1062c8763265'
PHASES = {0: 'idle', 1: 'wait', 2: 'bite', 3: 'success', 4: 'failed', 5: 'aborted'}
MODE_ACTION_ID = 918060288


def _list(o, obj, limit=32):
    count = o.integer(o.field(obj, '_size'))
    array = o.link(obj, '_items')
    o.integer(o.field(obj, '_version'))
    if not 0 <= count <= limit or o.integer(array+0x18) < count:
        raise ValueError('fishing HUD list bounds')
    return [o.ptr(array+0x20+index*8) for index in range(count)]


def _hud_buttons(o, objects, data, width, height):
    from mm_assist.memory.readers.inventory_ui import _graphic_hit
    hud = _unique(objects, 'HudActionUIComponent')
    scope = o.link(hud, 'uiResourceScope', 'UIResourceScope')
    if (o.flag(o.field(scope, 'isDestroyed')) or not o.flag(o.field(hud, 'isVisible'))
            or o.flag(o.field(hud, 'isTweening')) or o.flag(o.field(hud, 'isNeedUpdate'))):
        return {}
    ui = o.link(hud, 'ui', 'HudActionUI')
    controller = o.link(hud, 'uiController', 'HudActionUIController')
    if o.link(controller, 'resourceScope') != scope:
        raise ValueError('fishing HUD scope')
    group = o.link(ui, 'buttonSlotGroupControl', 'HudActionButtonSlotGroupControl')
    hits = {}
    for slot_name, model_name in (('mainSlotControl', 'mainSlotButtons'), ('subSlotControl', 'subSlotButtons')):
        slot = o.link(group, slot_name)
        models = _list(o, o.link(controller, model_name))
        model_ids = {o.integer(o.field(item, '<HudActionSheetId>k__BackingField')): item for item in models}
        if len(model_ids) != len(models):
            raise ValueError('fishing HUD duplicate models')
        container = o.link(slot, '<Container>k__BackingField', 'HudActionButtonSlotButtonControlContainer')
        for current in _list(o, o.link(container, 'buttonControls')):
            if o.name(current) not in {'BasicHudActionButtonControl', 'FishingPullingHudActionButtonControl'}:
                continue
            sheet_id = o.integer(o.field(current, '<HudActionSheetId>k__BackingField'))
            if sheet_id not in model_ids:
                continue
            base = o.link(current, 'baseControl', 'BaseHudActionButtonControl')
            if (o.link(base, 'owner') != current or o.link(base, '<CurrentSlot>k__BackingField') != slot
                    or not o.flag(o.field(base, '<IsVisible>k__BackingField'))):
                continue
            action = ('mode' if slot_name == 'subSlotControl' and sheet_id == MODE_ACTION_ID else
                      'cast' if slot_name == 'mainSlotControl' and data['button_state_raw'] == 6 else
                      'pull' if slot_name == 'mainSlotControl' and data['button_state_raw'] == 7 else '')
            if not action:
                continue
            button = o.link(base, '<Button>k__BackingField', 'ButtonControl')
            raw = o.typed(o.ptr(o.link(button, 'uiSlot', 'UISlot`1')+0x28), 'ButtonSlot')
            hit = _graphic_hit(o, raw, width, height, control=button)
            if hit is None or not hit['usable']:
                continue
            if action in hits:
                raise ValueError('fishing HUD ambiguous action')
            hits[action] = {**hit, 'identity': [hud, scope, controller, slot, model_ids[sheet_id], current, button]}
    return hits


def _mode_popup(o, ga, uiapi_rva, width, height):
    from mm_assist.memory.il2cpp import resolve_klass
    from mm_assist.memory.readers.living_skill_ui import _ui_instances
    from mm_assist.memory.readers.repair_intro import _inherited_field
    from mm_assist.memory.readers.facility_ui import read_owned_mmml_render
    from mm_assist.memory.readers.mmml_windows import read_mmml_windows
    stacking, instances = _ui_instances(o, resolve_klass(o.snapshot.handle, ga, uiapi_rva), allow_empty=True)
    name = 'FishingSwitchModePopupUIInstance'
    if name not in instances:
        return None
    if set(instances) != {name}:
        raise ValueError('fishing mode popup covered')
    instance = instances[name]
    if o.flag(_inherited_field(o, instance, 'resultIsSet')):
        raise ValueError('fishing mode popup closing')
    ui = o.ptr(_inherited_field(o, instance, 'handle'))
    vm = o.link(instance, 'viewModel', 'MMMLUIViewModel`2')
    controls = {'roots': None, 'bounds': {'confirm': [.25, .15], 'cancel': [.25, .15]},
                'events': {'confirm': ['confirmClicked'], 'cancel': ['cancelClicked']}}
    view = read_owned_mmml_render(o.snapshot, ga, ui, vm, root_controls_only=True,
                                  controls=controls, _validate=False)
    if view is None:
        raise ValueError('fishing mode popup model')
    attrs = {row['name']: row for row in view['render']['root_attributes']}
    flag = attrs.get('isSwitchToAutoMode', {})
    if (set(attrs) != {'cancelClicked', 'confirmClicked', 'isSwitchToAutoMode'}
            or flag.get('type') != 1 or flag.get('i32') not in (0, 1)
            or bool(flag['i32']) != o.flag(o.field(instance, 'isAutoModeEnabled'))):
        raise ValueError('fishing mode popup direction')
    windows = read_mmml_windows(o.snapshot.handle, ga, uiapi_rva, _snapshot=o.snapshot, _validate=False)
    visible = [row for row in (windows or {}).get('windows', ()) if row['window'] == view['window'] and row['visible']]
    if len(visible) != 1:
        raise ValueError('fishing mode popup visibility')
    sw, sh = view['screen_size']
    if abs(width/height-sw/sh) > .01:
        raise ValueError('fishing mode popup dimensions')
    buttons = {}
    for key, hit in view['buttons'].items():
        x, y, w, h = hit['rect']
        buttons[key] = {**hit, 'rect': [x*width/sw, y*height/sh, w*width/sw, h*height/sh],
                        'identity': [stacking, instance, ui, vm, *view['identity'], hit['control']]}
    return {'target_focused': bool(flag['i32']), 'buttons': buttons, 'identity': [stacking, instance, ui, vm]}

def _inventory(o, bag):
    from mm_assist.memory.readers.repair_intro import _inherited_field
    dictionary = o.link(bag, '<ConsumableStacks>k__BackingField', 'MMDictionary`2')
    count = o.integer(_inherited_field(o, dictionary, 'count'))
    if not 0 <= count <= 4096:
        raise ValueError('fishing inventory bound')
    result, counts, seen = {}, {}, set()
    if count:
        array = o.ptr(_inherited_field(o, dictionary, 'values'))
        if not count <= o.integer(array+0x18) <= 8192:
            raise ValueError('fishing inventory array')
        for index in range(count):
            item = o.ptr(array+0x20+index*8)
            if not item:
                continue
            o.typed(item, 'ConsumableStack')
            if item in seen:
                raise ValueError('fishing duplicate stack')
            seen.add(item)
            sheet = o.link(item, '<SheetData>k__BackingField', 'ConsumableSheetData')
            name = o.text(o.link(sheet, '<DisplayName>k__BackingField'))
            sheet_id = o.integer(o.field(sheet, '<Id>k__BackingField'))
            amount = struct.unpack('<q', o.raw(o.field(item, '<Count>k__BackingField'), 8))[0]
            if not name or sheet_id == 0 or not 0 < amount <= 10**12:
                raise ValueError('fishing inventory item')
            result[name] = result.get(name, 0)+amount
            counts[sheet_id] = counts.get(sheet_id, 0)+amount
    return result, counts


def _sample(o, objects):
    game = _unique(objects, 'FishingMiniGameComponent')
    fields = {
        'phase_raw': ('<FishingProgressStateType>k__BackingField', '<i'),
        'fishery_id': ('<TargetFisheryId>k__BackingField', '<i'),
        'selected_bait': ('<SelectedBait>k__BackingField', '<i'),
        'gauge': ('<CurrentGauge>k__BackingField', '<f'),
        'max_gauge': ('<MaxGauge>k__BackingField', '<f'),
        'cooldown': ('<PullingCooldownRemaining>k__BackingField', '<f'),
        'builtin_auto': ('<IsAutoModeEnabled>k__BackingField', '<?'),
        'chance_at': ('pullRodChanceEventEnableAt', '<f'),
        'phase_serial': ('processStageChanged', '<I'),
    }
    addresses = {key: (o.field(game, field), fmt) for key, (field, fmt) in fields.items()}
    low = min(address for address, _ in addresses.values())
    high = max(address+struct.calcsize(fmt) for address, fmt in addresses.values())
    if high-low > 256:
        raise ValueError('fishing component layout')
    def sample():
        raw = read_mem(o.snapshot.handle, low, high-low)
        if raw is None or len(raw) != high-low:
            raise ValueError('fishing volatile sample')
        return {key: struct.unpack_from(fmt, raw, address-low)[0] for key, (address, fmt) in addresses.items()}
    first, result = sample(), sample()
    if any(first[key] != result[key] for key in ('phase_raw', 'fishery_id', 'selected_bait', 'builtin_auto', 'phase_serial')):
        raise ValueError('fishing phase changed')
    button = _unique(objects, 'MainButtonStateComponent')
    result['button_state_raw'] = o.integer(o.field(button, '<MainButtonState>k__BackingField'))
    fishery = _unique(objects, 'FisheryComponent')
    result['available'] = o.flag(o.field(fishery, '<IsFishingAvailable>k__BackingField'))
    if (not all(math.isfinite(result[key]) for key in ('gauge', 'max_gauge', 'cooldown'))
            or result['max_gauge'] < 0 or result['cooldown'] < 0
            or result['phase_raw'] in (1, 2) and not 0 <= result['gauge'] <= result['max_gauge']):
        raise ValueError('fishing gauge bounds')
    return result


def read_fishing(handle, ga, uiapi_rva, width=None, height=None, *, framework_rva, inventory=False, budget_s=.25, diagnostics=None):
    snapshot = MemorySnapshot(handle, deadline=time.perf_counter()+budget_s)
    o = _Objects(snapshot)
    try:
        names = ('FishingMiniGameComponent', 'FisheryComponent', 'MainButtonStateComponent',
                 'ChannelIdentifierComponent', 'FrameworkSingleton', 'ConsumableInventoryComponent')
        if width is not None:
            names += ('HudActionUIComponent',)
        objects, _ = current_entity_components(snapshot, ga, framework_rva, names)
        identity = [_unique(objects, name) for name in names]
        channel = _unique(objects, 'ChannelIdentifierComponent')
        if o.flag(o.field(channel, '<IsChangingChannel>k__BackingField')):
            raise ValueError('fishing channel changing')
        channel_id = o.integer(o.field(channel, '<ChannelSheetId>k__BackingField'))
        if channel_id in (0, -1):
            raise ValueError('fishing channel unknown')
        items, counts = _inventory(o, _unique(objects, 'ConsumableInventoryComponent')) if inventory else (None, None)
        data = _sample(o, objects)
        popup = _mode_popup(o, ga, uiapi_rva, width, height) if width is not None else None
        hud_page = False
        if width is not None:
            from mm_assist.memory.il2cpp import resolve_klass
            from mm_assist.memory.readers.living_skill_ui import _ui_instances
            hud_page = not _ui_instances(o, resolve_klass(handle, ga, uiapi_rva), allow_empty=True)[1]
        buttons = _hud_buttons(o, objects, data, width, height) if hud_page and popup is None else {}
        hud_idle_page = hud_page and o.flag(o.field(_unique(objects, 'HudActionUIComponent'), 'isVisible'))
        stamp = time.time()
        if not snapshot.validate(diagnostics):
            return None
        return {'profile': 'fishing', 'sampled_ts': stamp, 'identity': identity,
                'channel_id': channel_id, 'data': data, 'inventory': items,
                'buttons': buttons, 'popup': popup, 'screen_size': [width, height],
                'hud_idle_page': hud_idle_page,
                'bait_count': counts.get(data['selected_bait'], 0) if counts is not None else None}
    except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
        if diagnostics is not None:
            diagnostics['error'] = str(exc)
        return None
