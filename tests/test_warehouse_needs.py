import copy

import pytest

from mm_assist.life_plan import bar_ui, snapshot
from mm_assist.life_plan.controller import LifeController, execution_items
from mm_assist.life_plan.planner import _virtual_have
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot
from test_need_items_completed_stock import reserves


def render(items, account=None, character=None, **kwargs):
    snap = LifeSnapshot(ok=True, items=items,
                        storage_items={'account': account or {}, 'character': character or {}}, **kwargs)
    return bar_ui.format_life_needs_block(LifeController(snapshot=snap))


def test_both_warehouses_and_bag_contribute_to_displayed_actual_stock():
    items = reserves(光輝結晶=194, 魔力藥草=2)
    text = render(items, {'魔力藥草': 3}, {'魔力藥草': 4})
    assert '魔力藥草 9/20' in text
    assert '背包' not in text and '仓库' not in text


def test_stored_finished_crystal_covers_recursive_ingredients():
    items = reserves()
    assert '魔力藥草 ' in render(items)
    text = render(items, {'光輝結晶': 3})
    assert '光輝結晶 201/200' in text
    assert '魔力藥草 ' not in text and '黏土 ' not in text


def test_stored_intermediate_and_confirmed_queue_are_credited_once():
    items = reserves(卓越繃帶=100, 合金鋼錠=94)
    text = render(items, {'合金鋼錠': 3}, facilities={'metal': (QueueSlot('合金鋼錠', False),)})
    assert '合金鋼錠 97/100' in text
    assert all(name + ' ' not in text for name in ['鐵礦石', '煤炭', '銅礦石'])
    assert '加工队列' not in text


def test_moving_material_from_bag_to_warehouse_keeps_total_and_need():
    items = reserves(魔力藥草=6)
    before = render(items)
    after = render({**items, '魔力藥草': 1}, {'魔力藥草': 5})
    assert '魔力藥草 6/10' in before and '魔力藥草 6/10' in after
    assert before == after


@pytest.mark.parametrize('storage,error', [(None, 'storage_unreadable'), (None, ''), ({'account': {'魔力藥草': 9999}}, '')])
def test_unknown_or_partial_storage_cannot_cover_need(storage, error):
    snap = LifeSnapshot(ok=True, items=reserves(), storage_items=storage, storage_error=error)
    text = bar_ui.format_life_needs_block(LifeController(snapshot=snap))
    assert '魔力藥草 0/10' in text
    assert '背包' not in text and '仓库' not in text
    assert '仓库9999' not in text


def test_failed_snapshot_does_not_credit_old_warehouse():
    snap = LifeSnapshot(ok=False, items=reserves(), storage_items={'account': {'光輝結晶': 999}, 'character': {}})
    text = bar_ui.format_life_needs_block(LifeController(snapshot=snap))
    assert '魔力藥草 0/10' in text and '光輝結晶 1197/' not in text


def test_display_does_not_make_stored_items_spendable_or_mutate_snapshot():
    snap = LifeSnapshot(ok=True, items=reserves(魔力藥草=1),
                        storage_items={'account': {'魔力藥草': 1574}, 'character': {}})
    old = copy.deepcopy(snap)
    state = LifeController(snapshot=snap)
    text = bar_ui.format_life_needs_block(state)
    assert '魔力藥草 1575/10' in text
    assert execution_items(state)['魔力藥草'] == _virtual_have(snap)['魔力藥草'] == 1
    assert snap == old


def test_total_only_display_when_list_is_split():
    snap = LifeSnapshot(ok=True, items=reserves(), taken_at=100,
                        storage_items={'account': {'魔力藥草': 2}, 'character': {}})
    caption, left, right = bar_ui.format_life_needs_columns(LifeController(snapshot=snap))
    assert '读数时刻：' in caption
    assert '背包' not in caption + left + right and '仓库' not in caption + left + right
    assert '魔力藥草 2/10' in left + right


@pytest.mark.parametrize('stored', [None, {'account': {'魔力藥草': 5}, 'character': {}}])
def test_snapshot_carries_storage_separately_on_same_handle(monkeypatch, stored):
    calls = []
    monkeypatch.setattr(snapshot, 'find_game_pid', lambda: 7)
    monkeypatch.setattr(snapshot, 'open_process', lambda pid: 12)
    monkeypatch.setattr(snapshot, 'close_handle', lambda h: calls.append(('close', h)))
    monkeypatch.setattr(snapshot, 'read_identity', lambda h, pid: {'pid': pid})
    monkeypatch.setattr(snapshot, 'prepare_hints', lambda pid: True)
    monkeypatch.setattr(snapshot, 'read_consumable_counts', lambda h, pid: {'魔力藥草': 1})
    monkeypatch.setattr(snapshot, 'read_facility_queues', lambda h, pid: {})
    monkeypatch.setattr(snapshot, 'read_facility_slot_caps', lambda h, pid: {})

    def storage(h, pid):
        calls.append(('storage', h, pid))
        return stored

    monkeypatch.setattr(snapshot, 'read_storage_counts', storage)
    result = snapshot._snapshot_body(100, include_tools=False)
    assert result.ok and result.items == {'魔力藥草': 1} and result.storage_items == stored
    assert result.storage_error == ('storage_unreadable' if stored is None else '')
    assert result.evidence['components']['storage']['readable'] is (stored is not None)
    assert calls == [('storage', 12, 7), ('close', 12)]
