import time

import pytest

from mm_assist.memory import process
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.repair_intro import _click_spots
from test_obtain_close_native import obtain


def event_tables(o,source):
    target=source['fact']['outside_close_identity'][2];system=o.link(target,'<UISystem>k__BackingField')
    dispatcher=o.link(system,'clickEventDispatcher');events=o.link(dispatcher,'eventSystem')
    picker=o.link(events,'eventSpotPicker');group=o.link(picker,'eventSpotTables')
    return system,dispatcher,o.link(group,'tables')


@pytest.mark.parametrize('removed',[0,1,3,19])
def test_first_event_dictionary_entry_skips_removed_slots(obtain,removed):
    o=obtain.o;_,_,table=event_tables(o,obtain.source);expected=o.dictionary(table);assert len(expected)==19
    array=o.link(table,'_entries');entry=o.ptr(o.ptr(array)+0x40);offset=o.fields(entry)['hashCode']-16
    for i in range(removed):obtain.put(array+0x20+i*24+offset,'<i',-1)
    fresh=_Objects(process.MemorySnapshot(1,reader=obtain.read,deadline=time.perf_counter()+3))
    assert fresh.dictionary(table,first_only=True)==expected[removed:][:1]
    assert fresh.dictionary(table)==expected[removed:]


def test_filter_preserves_every_recorded_click_target(obtain):
    o=obtain.o;system,dispatcher,table=event_tables(o,obtain.source);expected=[]
    for _,slots in o.dictionary(table):
        entries=o.dictionary(o.link(slots,'spotTable'),max_entries=4096)
        assert len({o.name(spot) for _,spot in entries})<=1
        expected.extend((dispatcher,game,spot) for game,spot in entries if o.name(spot)=='ClickUIEventSpot')
    assert len(expected)==67 and list(_click_spots(o,system))==expected
