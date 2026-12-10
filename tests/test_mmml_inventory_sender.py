import struct

import pytest

from test_facility_memory import arena, sample


@pytest.mark.parametrize('kind,count,ok', [('SizeAdjustmentSender', 1, True),
    ('SizeAdjustmentSender', 2, False), ('UnknownPlayer', 1, False)])
def test_mmml_checks_player_kind_before_instance_pointer(monkeypatch, kind, count, ok):
    mod, read, put, field, off, roots, calls = arena(sample(), monkeypatch)
    sender, klass, label = 0x9000000, 0x9001000, 0x9002000
    put(sender, struct.pack('<Q', klass))
    invalid_instance = 0x4489800000000000
    field(sender, 'Player.instance', invalid_instance)
    field(klass, 'klass.name', label)
    put(label, kind.encode() + b'\0' * 128)
    array = struct.unpack('<Q', read(1, roots['players'] + off['MMList.items'], 8))[0]
    field(array, 'Array.length', count + 1, 'I')
    put(array + off['Array.data'] + 8, struct.pack('<' + 'Q' * count, *([sender] * count)))
    field(roots['players'], 'MMList.size', count + 1, 'I')
    result = mod.read_active_facility(1, 1, 1, budget_s=2)
    assert (result is not None) is ok
    assert not any(a <= invalid_instance < a + n for a, n in calls)
