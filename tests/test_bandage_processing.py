
import pytest

from mm_assist.life_plan import bar_ui, planner
from mm_assist.life_plan.acquisition import acquisition_plan
from mm_assist.life_plan.execute import try_execute
from mm_assist.life_plan.recipes import RECIPES
from mm_assist.life_plan.types import LifeSnapshot, PlanItem, QueueSlot
from mm_assist.perception import process_sense
from test_bandage_reserve import FINISHED


CASES = (
    ('cloth', '高級布料+', 'cloth_standalone.png', (798, 706, 128, 38)),
    ('medicine', '傷痕花粉末', 'medicine_standalone.png', (1195, 1035, 158, 36)),
    ('medicine', '傷痕花粉末', 'medicine_list_20261011.png', (1195, 1035, 168, 36)),
)








def test_both_bandage_processing_recipes_fill_reported_slots_automatically():
    have = {**FINISHED, '卓越繃帶': 0, '高級布料': 236,
            '高級羊毛+': 680, '羊毛': 408, '傷痕花': 480}
    routes = acquisition_plan(have)
    assert not routes['manual_processing']
    assert {'高級布料+', '傷痕花粉末'} <= {r['name'] for r in routes['processing']}
    plan = planner.plan_life(LifeSnapshot(ok=True, items=have,
        facility_slot_caps={'metal': 5, 'wood': 5, 'cloth': 2, 'medicine': 1}))
    assert [(p.facility, p.recipe) for p in plan if p.kind == 'feed'] == [
        ('cloth', '高級布料+'), ('cloth', '高級布料+'), ('medicine', '傷痕花粉末')]
    assert not any(p.kind == 'feed' and p.recipe == '卓越繃帶' for p in plan)


def test_herb_supply_for_powder_uses_existing_registered_gathering_route():
    have = {**FINISHED, '卓越繃帶': 0, '高級布料+': 102}
    plan = planner.plan_life(LifeSnapshot(ok=True, items=have))
    assert any(p.recipe == '傷痕花' and p.gather_mode == 'process_mat' for p in plan)
    assert not any(p.kind == 'feed' and p.recipe == '傷痕花粉末' for p in plan)


@pytest.mark.parametrize('facility,name', [('cloth', '高級布料+'), ('medicine', '傷痕花粉末')])
def test_new_feed_recipes_reach_shared_executor_and_keep_material_checks(monkeypatch, facility, name):
    from mm_assist.life_execute import medicine_process
    from mm_assist.life_plan.types import ExecuteResult
    seen = []
    monkeypatch.setattr('mm_assist.life_execute.ui_act.pump_aborted', lambda: False)
    monkeypatch.setattr(medicine_process, '_run_process',
        lambda win, **kw: seen.append(kw) or ExecuteResult(True, 'done', 'observed'))
    item = PlanItem('p1', 'feed', name, facility=facility, recipe=name)
    assert try_execute(item, items={}).status == 'no_mats'
    assert seen == []
    assert try_execute(item, items=dict(RECIPES[name].inputs)).ok
    assert [(r['facility'], r['recipe']) for r in seen] == [(facility, name)]


def test_crafting_annotation_is_hidden_for_unfinished_bandage_and_elixir_goals():
    from mm_assist.life_plan.elixir_reserve import FOOD_GOALS
    text = bar_ui.format_need_items(status=True, have=FOOD_GOALS)
    assert '卓越繃帶 0/100' in text and '高級混合強化秘藥(山崩) 0/40' in text
    assert '人工製作' not in text and '人工制作' not in text
    assert '人工加工' not in text


def test_processing_already_in_queue_satisfies_deficit_without_repeated_feed():
    have = {**FINISHED, '卓越繃帶': 0, '高級布料+': 99, '傷痕花粉末': 115,
            '高級羊毛+': 1000, '羊毛': 1000, '傷痕花': 1000}
    plan = planner.plan_life(LifeSnapshot(ok=True, items=have, facilities={
        'cloth': (QueueSlot('高級布料+', False),),
        'medicine': (QueueSlot('傷痕花粉末', False),)}))
    assert not any(p.kind == 'feed' for p in plan)




def test_high_grade_cloth_without_plus_is_not_the_new_recipe(monkeypatch):
    from test_cloth_memory_identity import fixture
    frame,row=fixture();native=row['fact']
    assert process_sense.locate_process_recipe(frame,facility='cloth',name='高級布料+',memory_view=native)['ok']
    del native['named_buttons']['高級布料+']
    assert native['named_buttons']['高級布料']['usable']
    assert not process_sense.locate_process_recipe(frame,facility='cloth',name='高級布料+',memory_view=native)['ok']


def test_unknown_or_full_facility_capacity_does_not_queue_new_feeds():
    have = {**FINISHED, '卓越繃帶': 0, '高級布料': 236,
            '高級羊毛+': 680, '羊毛': 408, '傷痕花': 480}
    unknown = planner.plan_life(LifeSnapshot(ok=True, items=have, facility_slot_caps={}))
    assert not any(p.kind == 'feed' for p in unknown)
    full = planner.plan_life(LifeSnapshot(ok=True, items=have, facilities={
        'cloth': tuple(QueueSlot('高級布料+', False) for _ in range(5)),
        'medicine': tuple(QueueSlot('傷痕花粉末', False) for _ in range(5))}))
    assert not any(p.kind == 'feed' for p in full)
