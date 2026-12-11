import struct
import base64
import json
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from mm_assist.memory.readers import fishing
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers.living_skill_ui import _Objects


@pytest.mark.parametrize('state',['idle','cast','changed_owner'])
def test_current_short_cast_prompt_binds_real_hud_control_without_images(monkeypatch,state):
    source=json.loads((Path(__file__).parent/'fixtures/fishing_cast_current_20261211.json').read_text(encoding='utf8'))['idle' if state=='idle' else 'cast']
    pages={int(a):bytearray(zlib.decompress(base64.b64decode(b))) for a,b in source['memory_pages_zlib_base64'].items()}
    direct={r['address']:bytes.fromhex(r['hex']) for r in source['direct_reads']}
    def read(handle,address,size):
        if address in direct and len(direct[address])==size:return direct[address]
        result=[]
        while size:
            base=address-address%4096
            if base not in pages:return None
            count=min(size,4096-address%4096)
            result.append(bytes(pages[base][address%4096:address%4096+count]));address+=count;size-=count
        return b''.join(result)
    snapshot=MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3)
    o=_Objects(snapshot)
    if state=='changed_owner':
        current=source['fact']['buttons']['cast']['identity'][5]
        address=o.field(o.link(current,'baseControl'),'owner')
        pages[address-address%4096][address%4096:address%4096+8]=b'\0'*8
        o=_Objects(MemorySnapshot(1,reader=read,deadline=time.perf_counter()+3))
    monkeypatch.setattr(fishing,'read_mem',read)
    data=fishing._sample(o,source['objects'])
    buttons=fishing._hud_buttons(o,source['objects'],data,1920,1440)
    assert data==source['fact']['data']
    if state=='cast':
        assert buttons==source['fact']['buttons'] and buttons['cast']['usable']
        x,y,w,h=buttons['cast']['rect']
        assert (round(x+w/2),round(y+h/2))==(1805,1325)
    else:assert not buttons


def game_bytes(*, phase=2, gauge=70., maximum=100., auto=False, serial=4):
    raw = bytearray(60)
    for offset, fmt, value in ((0, '<i', phase), (4, '<i', 80), (16, '<f', maximum),
                               (20, '<f', gauge), (24, '<f', 0.), (32, '<?', auto),
                               (36, '<i', 0), (48, '<f', 10.), (56, '<I', serial)):
        struct.pack_into(fmt, raw, offset, value)
    return bytes(raw)


class Objects:
    snapshot = SimpleNamespace(handle=1)
    def field(self, obj, key):
        fields = {'<FishingProgressStateType>k__BackingField': 0, '<TargetFisheryId>k__BackingField': 4,
                  '<MaxGauge>k__BackingField': 16, '<CurrentGauge>k__BackingField': 20,
                  '<PullingCooldownRemaining>k__BackingField': 24, '<IsAutoModeEnabled>k__BackingField': 32,
                  '<SelectedBait>k__BackingField': 36, 'pullRodChanceEventEnableAt': 48, 'processStageChanged': 56}
        return 100+fields[key] if obj == 10 else (obj, key)
    def integer(self, address):return 7
    def flag(self, address):return True


def test_volatile_gauge_can_change_while_owner_and_phase_stay_bound(monkeypatch):
    objects = {'FishingMiniGameComponent': [10], 'FisheryComponent': [20], 'MainButtonStateComponent': [30]}
    blocks = iter((game_bytes(gauge=70), game_bytes(gauge=72)))
    monkeypatch.setattr(fishing, 'read_mem', lambda *args: next(blocks))
    value = fishing._sample(Objects(), objects)
    assert value['gauge'] == 72 and value['phase_raw'] == 2
    blocks = iter((game_bytes(phase=2), game_bytes(phase=3)))
    with pytest.raises(ValueError, match='phase changed'):fishing._sample(Objects(), objects)
    blocks = iter((game_bytes(), game_bytes(gauge=101)))
    with pytest.raises(ValueError, match='gauge bounds'):fishing._sample(Objects(), objects)
    objects['FishingMiniGameComponent'] = [10, 11]
    with pytest.raises(ValueError, match='ownership'):fishing._sample(Objects(), objects)


def test_terminal_stage_retains_raw_gauge_without_using_it_as_active_progress(monkeypatch):
    objects = {'FishingMiniGameComponent': [10], 'FisheryComponent': [20], 'MainButtonStateComponent': [30]}
    monkeypatch.setattr(fishing, 'read_mem', lambda *args: game_bytes(phase=5, gauge=500, maximum=0))
    result = fishing._sample(Objects(), objects)
    assert result['phase_raw'] == 5 and result['max_gauge'] == 0 and result['gauge'] == 500


def test_reader_rejects_channel_changes_unknown_ownership_and_invalidated_snapshot(monkeypatch):
    validation = [True]
    changing = [False]
    class BoundObjects:
        def __init__(self, snapshot):pass
        def field(self, obj, key):return key
        def flag(self, field):return changing[0]
        def integer(self, field):return 99
    monkeypatch.setattr(fishing, '_Objects', BoundObjects)
    monkeypatch.setattr(fishing, 'MemorySnapshot', lambda *a, **k: SimpleNamespace(validate=lambda d: validation[0]))
    names = ('FishingMiniGameComponent', 'FisheryComponent', 'MainButtonStateComponent',
             'ChannelIdentifierComponent', 'FrameworkSingleton', 'ConsumableInventoryComponent')
    objects = {name: [index+1] for index, name in enumerate(names)}
    monkeypatch.setattr(fishing, 'current_entity_components', lambda *a: (objects, {}))
    monkeypatch.setattr(fishing, '_sample', lambda *a: {'selected_bait': 0})
    assert fishing.read_fishing(1, 2, 3, framework_rva=4)['identity'] == [1, 2, 3, 4, 5, 6]
    validation[0] = False
    assert fishing.read_fishing(1, 2, 3, framework_rva=4) is None
    validation[0], changing[0] = True, True
    assert fishing.read_fishing(1, 2, 3, framework_rva=4) is None
    changing[0] = False
    objects['ConsumableInventoryComponent'] = []
    assert fishing.read_fishing(1, 2, 3, framework_rva=4) is None
