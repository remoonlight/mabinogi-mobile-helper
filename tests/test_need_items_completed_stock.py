import copy

import pytest

from mm_assist.life_plan import bar_ui
from mm_assist.life_plan.controller import LifeController
from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS, FOOD_GOALS, MOUNTAIN_NAME
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot


def reserves(**changes):
    return {'合金鋼錠': 100, '高級木材': 100, '高級布料': 100,
            MOUNTAIN_NAME: 40, '卓越繃帶': 0, **FOOD_GOALS,
            '高級布料+': 102, '傷痕花粉末': 120,
            **dict.fromkeys(CRYSTAL_VARIANTS, 201), '光輝結晶': 198, **changes}


def render(items, slots=(), facility='medicine'):
    snapshot = LifeSnapshot(ok=True, items=items, facilities={facility: slots})
    return bar_ui.format_life_needs_block(LifeController(snapshot=snapshot))


@pytest.mark.parametrize('done', [True, False])
def test_queued_crystal_covers_ingredients_without_inflating_bag_stock(done):
    items = reserves()
    original = copy.deepcopy(items)
    assert '魔力藥草 0/10' in render(items)
    text = render(items, (QueueSlot('光輝結晶(幽靈螢火蟲)', done, sheet_id=1972350094),))
    assert '魔力藥草 ' not in text and '黏土 ' not in text
    assert '光輝結晶 198/200' in text and '加工队列' not in text
    assert items == original


def test_partial_queue_deducts_only_covered_batches():
    text = render(reserves(光輝結晶=194),
                  (QueueSlot('光輝結晶(幽靈螢火蟲)', True, sheet_id=1972350094),))
    assert '魔力藥草 0/10' in text and '黏土 0/3' in text
    assert '光輝結晶 194/200' in text and '加工队列' not in text


def test_completed_intermediate_removes_its_upstream_materials():
    items = reserves(卓越繃帶=100, 合金鋼錠=97)
    assert '鐵礦石 ' in render(items)
    text = render(items, (QueueSlot('合金鋼錠', True),), facility='metal')
    assert all(name + ' ' not in text for name in ['鐵礦石', '煤炭', '銅礦石'])
    assert '合金鋼錠 97/100' in text and '加工队列' not in text


def test_refresh_after_claim_keeps_material_deduction_and_updates_actual_stock():
    items = reserves()
    queued = render(items, (QueueSlot('光輝結晶(幽靈螢火蟲)', True, sheet_id=1972350094),))
    received = render({**items, '光輝結晶': 201})
    assert '魔力藥草 ' not in queued and '魔力藥草 ' not in received
    assert '光輝結晶 201/200' in received and '加工队列' not in received


def test_unverified_queue_does_not_reduce_material_demand():
    text = render(reserves(), (QueueSlot('光輝結晶', True, sheet_id=1),))
    assert '魔力藥草 0/10' in text and '加工队列' not in text


def test_failed_snapshot_does_not_credit_unverified_queue():
    snapshot = LifeSnapshot(ok=False, items=reserves(), error='facility_read_failed',
        facilities={'medicine': (QueueSlot('光輝結晶(幽靈螢火蟲)', True, sheet_id=1972350094),)})
    text = bar_ui.format_life_needs_block(LifeController(snapshot=snapshot))
    assert '魔力藥草 0/10' in text and '加工队列' not in text


@pytest.mark.parametrize('finished,herbs', [(0, 3350), (50, 1700), (100, 0)])
def test_finished_bandages_deduct_all_five_crystal_branches(finished, herbs):
    items = reserves(卓越繃帶=finished, **dict.fromkeys(CRYSTAL_VARIANTS, 0))
    text = render(items)
    if herbs:
        assert f'魔力藥草 0/{herbs}' in text
    else:
        assert '魔力藥草 ' not in text
