from mm_assist.memory.readers import facility_queue as fq
from mm_assist.life_plan.bar_ui import format_process_status
from mm_assist.life_plan.types import QueueSlot


def test_capacity_discovery_reaches_current_component_and_reuses_verified_hint(monkeypatch):
    cfg = fq._cfg()
    klass = int(cfg['typeinfo_rva']['AlteringFacilityQueueComponent'], 0)
    hints = {}
    calls = []
    pairs = [(0, 6), (1, 6), (2, 6), (3, 6), (4, 6), (5, 6)]
    monkeypatch.setattr(fq, 'module_base', lambda *a: 1)
    monkeypatch.setattr(fq, 'resolve_klass', lambda h, ga, rva: rva)
    monkeypatch.setattr(fq, 'load_hint', lambda h, pid, kind, k: hints.get(kind))
    monkeypatch.setattr(fq, 'save_hint', lambda pid, kind, ptr: hints.update({kind: ptr}))
    monkeypatch.setattr(fq, 'read_ptr', lambda h, a: {0x1000: klass, 0x1028: 0x3000}.get(a))
    monkeypatch.setattr(fq, 'read_u32', lambda h, a: 6 if a == 0x3034 else None)
    monkeypatch.setattr(fq, 'iter_key_int_pairs', lambda *a: iter(pairs))

    def scan(h, k, *, max_wall_s, hit_filter, **kwargs):
        calls.append(k)
        return [0x1000] if max_wall_s >= 13.34 and k == klass and hit_filter('_', 0x1000) else []

    monkeypatch.setattr(fq, 'scan_klass_objects', scan)
    assert fq.read_facility_slot_caps(None, 7) == dict.fromkeys(('metal', 'wood', 'cloth', 'medicine', 'food'), 6)
    assert calls == [klass]
    pairs[0] = (0, 5)
    assert fq.read_facility_slot_caps(None, 7)['metal'] == 5
    assert calls == [klass]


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
