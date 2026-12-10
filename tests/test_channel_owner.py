import copy,time

import pytest
import test_scene_owner as captured_scene
from mm_assist.memory import process
from mm_assist.memory.readers.living_skill_ui import _Objects


@pytest.fixture
def current(monkeypatch):
    monkeypatch.setattr(captured_scene,'SOURCE',captured_scene.SOURCE.with_name('channel_owner_20261207.json'))
    return captured_scene.arena(monkeypatch)


def test_current_typed_channel_matches_framework_without_numeric_guess(current):
    reader,source,*_=current
    for _ in range(2):
        info=reader._read_once();row=source['samples'][0]
        assert info.channel_sheet_id==row['channel']==1435069363
        assert (info.in_dungeon,info.in_normal_field,info.changing_channel)==(False,True,False)
        assert 'channel' in info.source_hits


@pytest.mark.parametrize('change',['mismatch','zero','invalid','flag','snapshot'])
def test_unverified_channel_does_not_reuse_previous_fact(current,monkeypatch,change):
    reader,source,read,put,ptr=current
    previous=reader._read_once();reader._cache=copy.deepcopy(previous)
    assert previous.channel_sheet_id==source['samples'][0]['channel']
    o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+2))
    root=reader._objs['FrameworkSingleton'][0];component=reader._objs['ChannelIdentifierComponent'][0]
    if change in ('zero','invalid'):
        value=0 if change=='zero' else -1
        put(o.field(root,'<CurrentChannelSheetId>k__BackingField'),'<i',value)
        put(o.field(component,'<ChannelSheetId>k__BackingField'),'<i',value)
    elif change=='mismatch':put(o.field(root,'<CurrentChannelSheetId>k__BackingField'),'<i',75)
    elif change=='flag':put(o.field(component,'<IsChangingChannel>k__BackingField'),'<B',128)
    else:monkeypatch.setattr(process.MemorySnapshot,'validate',lambda *a,**kw:False)
    info=reader._sticky_merge(reader._read_once())
    assert info.channel_sheet_id is None
    assert info.in_dungeon is info.in_normal_field is info.changing_channel is None
    assert 'channel' not in info.source_hits and 'channel*' not in info.source_hits


def test_negative_sheet_key_is_signed_and_requires_independent_agreement(current):
    reader,source,read,put,ptr=current;reader._read_once()
    o=_Objects(process.MemorySnapshot(1,deadline=time.perf_counter()+2))
    for obj,key in ((reader._objs['FrameworkSingleton'][0],'<CurrentChannelSheetId>k__BackingField'),
                    (reader._objs['ChannelIdentifierComponent'][0],'<ChannelSheetId>k__BackingField')):
        put(o.field(obj,key),'<i',-1234567)
    assert reader._read_once().channel_sheet_id==-1234567
