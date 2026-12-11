from __future__ import annotations

from test_current_facility_caps import cap_memory

import struct
from unittest.mock import patch

import pytest

from mm_assist.memory.readers import facility_queue as fq
from mm_assist.memory.readers.facility_queue import (
    progress_from_ticks,
    resolve_sheet_name,
    sheet_facility_type,
    ticks_to_seconds,
)
from mm_assist.memory.readers.mm_dict import iter_key_int_pairs


def test_sheet_id_maps_juice():
    assert resolve_sheet_name(393824971) == "淨淨蘑菇汁液"


def test_metal_facility_type_is_zero():
    assert sheet_facility_type(332636885) == 0
    assert sheet_facility_type(1793283870) == 0
    assert sheet_facility_type(999999999) == -1


def test_progress_half_hour_on_one_hour_job():
    hour = 36_000_000_000
    start = 1_000_000_000_000_000
    end = start + hour
    ratio, remain = progress_from_ticks(start, end, now=start + hour // 2)
    assert 0.49 <= ratio <= 0.51
    assert 1700 <= remain <= 1900


def test_progress_done_when_past_end():
    start, end = 100, 200
    ratio, remain = progress_from_ticks(start, end, now=250)
    assert ratio == 1.0
    assert remain == 0.0


def test_ticks_to_seconds_dotnet():
    assert abs(ticks_to_seconds(10_000_000) - 1.0) < 1e-6


@pytest.mark.parametrize("remaining_ms", [500, 10_000_000, 12_800_000])
def test_remaining_seconds_use_timestamp_unit_not_delta_size(remaining_ms):


    now = 1_790_866_419_819
    start = now - 1000
    ratio, remain = progress_from_ticks(start, now + remaining_ms, now=now)
    assert 0 <= ratio <= 1
    assert remain == pytest.approx(remaining_ms / 1000)


def test_tick_timestamp_keeps_subsecond_precision_near_completion():
    start = 1_790_866_419_819_0000
    ratio, remain = progress_from_ticks(start, start + 10_000_000, now=start + 9_500_000)
    assert ratio == pytest.approx(0.95)
    assert remain == pytest.approx(0.05)


def test_read_slot_caps_accepts_current_six_and_leaves_invalid_capacity_unknown(cap_memory):
    m = cap_memory
    m.write(m.dictionary+m.off['MMDictionary.count'], '<i', 5)
    for i,(key,value) in enumerate([(0,6),(1,1),(2,8),(4,5),(5,6)]):
        m.write(m.keys+m.off['Il2CppArray.vector']+i*4,'<i',key)
        m.write(m.values+m.off['Il2CppArray.vector']+i*4,'<i',value)
    assert m.observe() == {'metal': 6, 'wood': 1, 'cloth': 8, 'medicine': 5, 'food': 6}
    m.write(m.dictionary+m.off['MMDictionary.count'], '<i', 4)
    for i,(key,value) in enumerate([(0,5),(1,0),(2,9),(4,-1)]):
        m.write(m.keys+m.off['Il2CppArray.vector']+i*4,'<i',key)
        m.write(m.values+m.off['Il2CppArray.vector']+i*4,'<i',value)
    assert m.observe() == {'metal': 5}
    m.write(m.keys+m.off['Il2CppArray.vector']+4,'<i',0)
    assert m.observe() is None


def test_iter_key_int_pairs_reads_i32_stride4():
    offs = {
        "count": 0x34,
        "keys": 0x10,
        "values": 0x18,
        "arr_max": 0x18,
        "arr_vec": 0x20,
    }
    blobs: dict[int, bytes] = {
        0x1010: (0x2000).to_bytes(8, "little"),
        0x1018: (0x3000).to_bytes(8, "little"),
        0x1034: (2).to_bytes(4, "little"),
        0x2018: (2).to_bytes(4, "little"),
        0x2020: (0).to_bytes(4, "little"),
        0x2024: (1).to_bytes(4, "little"),
        0x3018: (2).to_bytes(4, "little"),
        0x3020: (5).to_bytes(4, "little", signed=True),
        0x3024: (5).to_bytes(4, "little", signed=True),
    }

    def fake_read_mem(_h, addr: int, size: int) -> bytes | None:
        raw = blobs.get(int(addr))
        if raw is None:
            return None
        return raw[:size]

    def fake_read_u32(_h, addr: int) -> int | None:
        raw = fake_read_mem(_h, addr, 4)
        if not raw or len(raw) < 4:
            return None
        return struct.unpack("<I", raw)[0]

    def fake_read_ptr(_h, addr: int) -> int | None:
        raw = fake_read_mem(_h, addr, 8)
        if not raw or len(raw) < 8:
            return None
        return struct.unpack("<Q", raw)[0]

    with (
        patch("mm_assist.memory.readers.mm_dict.read_mem", fake_read_mem),
        patch("mm_assist.memory.readers.mm_dict.read_u32", fake_read_u32),
        patch("mm_assist.memory.readers.mm_dict.read_ptr", fake_read_ptr),
    ):
        pairs = list(iter_key_int_pairs(object(), 0x1000, offs))
    assert pairs == [(0, 5), (1, 5)]
