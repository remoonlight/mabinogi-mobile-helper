import pytest

from mm_assist.life_plan import bar_ui, planner
from mm_assist.life_plan.acquisition import acquisition_plan
from mm_assist.life_plan.elixir_reserve import MOUNTAIN_NAME,FOOD_GOALS
from mm_assist.life_plan.recipes import display_need_totals
from mm_assist.life_plan.types import LifeSnapshot


FINISHED = {'合金鋼錠': 100, '高級木材': 100, '高級布料': 100,
            MOUNTAIN_NAME: 40, '卓越繃帶': 100,**FOOD_GOALS}


def test_bandage_goal_is_visible_and_finished_stock_removes_material_demand():
    assert planner.necessary_desired(FINISHED) == FINISHED
    text = bar_ui.format_need_items(status=True, have=FINISHED)
    assert text.count('卓越繃帶 100/100') == 1
    assert '人工製作' not in text
    assert all(p.gather_mode == 'skill' for p in planner.plan_life(
        LifeSnapshot(ok=True, items=FINISHED)))


@pytest.mark.parametrize('stock,batches', [(0, 20), (1, 20), (5, 19), (96, 1), (99, 1), (100, 0), (101, 0)])
def test_bandage_materials_round_remaining_finished_stock_to_batches(stock, batches):
    have = {**FINISHED, '卓越繃帶': stock}
    desired = planner.necessary_desired(have)
    assert desired['卓越繃帶'] == 100
    assert desired.get('高級布料+', 0) == (batches * 5 + 2) // 3 * 3
    assert desired.get('傷痕花粉末', 0) == (batches * 6 + 4) // 5 * 5
    for name in ('火苗結晶', '冰霜結晶', '電氣結晶', '光輝結晶', '封印結晶'):
        assert desired.get(name, 0) == (batches * 10 + 2) // 3 * 3


def test_bandage_routes_and_shared_cloth_stock_reach_real_planner():
    have = {**FINISHED, '卓越繃帶': 0}
    original = dict(have)
    routes = acquisition_plan(have)
    bandage = next(r for r in routes['manual_crafting'] if r['name'] == '卓越繃帶')
    assert bandage['missing'] == 100 and bandage['batch_output'] == 5
    assert bandage['ingredients']['高級布料+'] == 5
    assert not routes['manual_processing']
    assert {'高級布料+', '傷痕花粉末'} <= {r['name'] for r in routes['processing']}
    totals = {name: (got, want) for name, got, want in display_need_totals(
        have, planner.necessary_desired(have))}
    assert totals['高級布料'] == (100, 236)
    text = bar_ui.format_need_items(status=True, have=have)
    assert '卓越繃帶 0/100' in text
    assert '高級布料+ 0/102' in text
    assert '傷痕花粉末 0/120' in text
    assert '人工製作' not in text and '人工加工' not in text
    assert text.count('高級布料 ') == 1
    plan = planner.plan_life(LifeSnapshot(ok=True, items={**have, '布料+': 3,
        '高級羊毛': 15, '羊毛': 8}))
    assert any(p.kind == 'feed' and p.recipe == '高級布料' for p in plan)
    assert not any(p.kind == 'feed' and p.recipe == '卓越繃帶' for p in plan)
    assert have == original


def test_existing_bandage_material_stock_prevents_extra_gathering_or_processing():
    have = {**FINISHED, '卓越繃帶': 0, '高級布料+': 100, '傷痕花粉末': 120,
            **dict.fromkeys(('火苗結晶', '冰霜結晶', '電氣結晶', '光輝結晶', '封印結晶'), 200)}
    routes = acquisition_plan(have)
    assert not routes['gather'] and not routes['processing'] and not routes['manual_processing']
    assert not routes['manual_materials']
    assert [r['name'] for r in routes['manual_crafting']] == ['卓越繃帶']
    assert all(p.gather_mode == 'skill' for p in planner.plan_life(
        LifeSnapshot(ok=True, items=have)))


def test_partial_processing_stock_rounds_only_the_remaining_shortage():
    have = {**FINISHED, '卓越繃帶': 0, '高級布料+': 1, '傷痕花粉末': 1}
    desired = planner.necessary_desired(have)
    assert desired['高級布料+'] == 100
    assert desired['傷痕花粉末'] == 121
    routes = acquisition_plan(have)
    assert {r['name']: r['missing'] for r in routes['processing']
            if r['name'] in {'高級布料+', '傷痕花粉末'}} == {
        '高級布料+': 99, '傷痕花粉末': 120}
