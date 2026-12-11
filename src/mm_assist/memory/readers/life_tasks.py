from __future__ import annotations

import math
import struct
import time

from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.system_containers import current_entity_components


def _i64(o, address):
    return struct.unpack('<q', o.raw(address, 8))[0]


def _unique(objects, name):
    values = objects.get(name, ())
    if len(values) != 1:
        raise ValueError('task component ownership:' + name)
    return values[0]


def _fishing(o, objects):
    game = _unique(objects, 'FishingMiniGameComponent')
    fishery = _unique(objects, 'FisheryComponent')
    button = _unique(objects, 'MainButtonStateComponent')
    result = {}
    for label, key in (('phase_raw', 'FishingProgressStateType'), ('fishery_id', 'TargetFisheryId'),
                       ('selected_bait', 'SelectedBait'), ('applied_bait', 'AppliedBait')):
        result[label] = o.integer(o.field(game, '<' + key + '>k__BackingField'))
    for label, key in (('gauge', 'CurrentGauge'), ('max_gauge', 'MaxGauge'),
                       ('cooldown', 'PullingCooldownRemaining')):
        result[label] = o.floating(o.field(game, '<' + key + '>k__BackingField'))
    result['builtin_auto'] = o.flag(o.field(game, '<IsAutoModeEnabled>k__BackingField'))
    result['available'] = o.flag(o.field(fishery, '<IsFishingAvailable>k__BackingField'))
    result['button_state_raw'] = o.integer(o.field(button, '<MainButtonState>k__BackingField'))
    result['pull_chance_at'] = o.floating(o.field(game, 'pullRodChanceEventEnableAt'))
    if (not all(math.isfinite(result[key]) for key in ('gauge', 'max_gauge', 'cooldown'))
            or not 0 <= result['gauge'] <= result['max_gauge'] or result['cooldown'] < 0):
        raise ValueError('fishing gauge bounds')
    return result


def _quests(o, objects):
    from mm_assist.memory.readers.repair_intro import _inherited_field

    component = _unique(objects, 'QuestComponent')
    dictionary = o.link(component, '<ActiveQuests>k__BackingField')
    if o.name(dictionary) not in {'MMDictionary`2', 'CommonDictionary`2'}:
        raise ValueError('quest dictionary type')
    field = lambda key: _inherited_field(o, dictionary, key)
    count = o.integer(field('count'))
    o.integer(field('version'))
    keys, values = o.ptr(field('keys')), o.ptr(field('values'))
    if (not 0 <= count <= 1024 or o.name(values) != 'ActiveQuest[]'
            or any(not count <= o.integer(array+0x18) <= 4096 for array in (keys, values))):
        raise ValueError('quest dictionary bounds')
    ids = struct.unpack('<'+'q'*count, o.raw(keys+0x20, count*8)) if count else ()
    if len(set(ids)) != count or any(value <= 0 for value in ids):
        raise ValueError('quest instance keys')
    quests = []
    for index, quest_id in enumerate(ids):
        quest = o.typed(o.ptr(values+0x20+index*8), 'ActiveQuest')
        if _i64(o, o.field(quest, '<InstanceId>k__BackingField')) != quest_id:
            raise ValueError('quest instance binding')
        data = o.link(quest, '<QuestStaticData>k__BackingField', 'QuestStaticData')
        static_id = _i64(o, o.field(data, '<Id>k__BackingField'))
        character = _i64(o, o.field(quest, 'characterId'))
        if static_id <= 0 or character <= 0:
            raise ValueError('quest character/static identity')
        objectives = o.link(quest, '<Objectives>k__BackingField', 'List`1')
        size = o.integer(o.field(objectives, '_size'))
        array = o.link(objectives, '_items')
        o.integer(o.field(objectives, '_version'))
        if not 0 <= size <= 64 or o.integer(array+0x18) < size:
            raise ValueError('quest objective bounds')
        rows = []
        for item in range(size):
            objective = o.typed(o.ptr(array+0x20+item*8), 'QuestObjective')
            if o.link(objective, '<OwnerActiveQuest>k__BackingField') != quest:
                raise ValueError('quest objective owner')
            current = _i64(o, o.field(objective, '<Count>k__BackingField'))
            goal = _i64(o, o.field(objective, 'goal'))
            if current < 0 or goal < 0:
                raise ValueError('quest objective values')
            rows.append({'current': current, 'goal': goal})
        quests.append({'instance_id': quest_id, 'static_id': static_id, 'character_id': character,
            'npc_id': o.integer(o.field(data, '<Sender>k__BackingField')),
            'step': o.integer(o.field(quest, '<StepIndex>k__BackingField')),
            'rewarded': o.flag(o.field(quest, '<IsRewarded>k__BackingField')),
            'objectives': rows})
    if len({quest['character_id'] for quest in quests}) > 1:
        raise ValueError('quest mixed character ownership')
    return {'quests': quests}


def read_task_state(handle, ga, uiapi_rva, *, framework_rva, _profile,
                    budget_s=.25, diagnostics=None):
    snapshot = MemorySnapshot(handle, deadline=time.perf_counter()+budget_s)
    o = _Objects(snapshot)
    try:
        if _profile not in {'fishing', 'parttime', 'noticeboard'}:
            raise ValueError('task profile')
        names = (('FishingMiniGameComponent', 'FisheryComponent', 'MainButtonStateComponent')
                 if _profile == 'fishing' else ('QuestComponent',))
        names += ('ChannelIdentifierComponent', 'FrameworkSingleton')
        objects, _ = current_entity_components(snapshot, ga, framework_rva, names)
        channel = _unique(objects, 'ChannelIdentifierComponent')
        if o.flag(o.field(channel, '<IsChangingChannel>k__BackingField')):
            raise ValueError('task scene changing')
        data = _fishing(o, objects) if _profile == 'fishing' else _quests(o, objects)
        identity = [_unique(objects, name) for name in names]
        channel_id = o.integer(o.field(channel, '<ChannelSheetId>k__BackingField'))
        if channel_id in (0, -1):
            raise ValueError('task channel unavailable')
        if not snapshot.validate(diagnostics):
            return None
        return {'profile': 'task_state', 'task_profile': _profile, 'sampled_ts': time.time(),
                'identity': identity, 'channel_id': channel_id,
                'data': data, 'controls_verified': False}
    except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
        if diagnostics is not None:
            diagnostics['error'] = str(exc)
        return None
