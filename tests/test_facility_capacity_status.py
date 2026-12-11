from test_current_facility_caps import cap_memory
from mm_assist.memory.readers import facility_queue as fq
from mm_assist.life_plan.bar_ui import format_process_status
from mm_assist.life_plan.types import QueueSlot


def test_capacity_discovery_uses_current_component_without_heap_scanning(cap_memory):
    m = cap_memory
    assert m.source['before'] == m.source['after']
    assert m.source['snapshots'][0]['validations'] == [True]
    assert m.observe() == dict.fromkeys(('metal', 'wood', 'cloth', 'medicine', 'food'), 6)
    m.write(m.values+m.off['Il2CppArray.vector'], '<i', 5)
    assert m.observe()['metal'] == 5


def test_processing_status_keeps_known_slots_without_repeated_explanations():
    text = format_process_status(ok=True, last_scan_at=1, slot_caps={},
                                 slots={'metal': (QueueSlot('鋼錠', True),)})
    assert '金属：1 ？' in text
    assert '木材：？' in text
    assert '容量待' not in text
    assert '—' not in text


def test_processing_status_uses_six_verified_slots():
    text = format_process_status(ok=True, last_scan_at=1,
                                 slot_caps=dict.fromkeys(('metal', 'wood', 'cloth', 'medicine', 'food'), 6))
    assert '金属：— — — — — —' in text
    assert '？' not in text
