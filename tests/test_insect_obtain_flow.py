from native_geometry import synthetic_frame
from synthetic_insect_facts import card as native_card, obtain as native_obtain, recipe as native_recipe
from types import SimpleNamespace
import json

import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import insect_obtain as flow
from mm_assist.life_plan.types import ExecuteResult
from mm_assist.perception import insect_obtain_sense as sense
from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests


def image(key):
    return synthetic_frame(ROOT / 'tests/fixtures/insect_obtain' / (key + '.png'))


@pytest.fixture(autouse=True)
def clean():
    flow.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests()
    yield
    flow.reset_insect_visits_for_tests()
    reset_stage_gates_for_tests()


@pytest.mark.parametrize('mat,prefix,other', [
    ('獨角仙', 'beetle', 'firefly'), ('滴答螢火蟲', 'firefly', 'beetle'),
])
def test_original_recipe_and_obtain_pages_distinguish_materials(mat, prefix, other):
    assert sense.phase(image(prefix + '_recipe'), mat, memory_view=native_recipe(mat)) == 'recipe'
    assert sense.phase(image(prefix + '_obtain'), mat, memory_view=native_obtain(mat)) == 'obtain'
    assert sense.phase(image(other + '_recipe'), mat, memory_view=native_recipe('滴答螢火蟲' if mat=='獨角仙' else '獨角仙')) == ''
    assert sense.phase(image(other + '_obtain'), mat, memory_view=native_obtain('滴答螢火蟲' if mat=='獨角仙' else '獨角仙')) == ''
    xy = sense.locate(image(prefix + '_obtain'), 'insect_entry', roi=(.52,.18,.40,.28), memory_view=native_obtain(mat,xy=(1200,460 if mat=='獨角仙' else 344),size=tuple(image(prefix+'_obtain').shape[1::-1])))
    assert xy is not None
    assert (420 < xy[1] < 500) if mat == '獨角仙' else (300 < xy[1] < 390)


def harness(monkeypatch, phases, *, stale=False, mat="獨角仙"):
    from test_insect_native import fact,synthetic_items_view
    class Frame:
        shape=(1440,1920,3)
        size=1440*1920*3
    ticks = [1000.0]
    index = [0]
    clicks = []
    frames = [Frame() for _ in phases]
    monkeypatch.setattr(sense, 'locate', lambda *a, **kw: (10, 20))
    monkeypatch.setattr(sense, 'material_xy', lambda *a, **kw: (30, 40))
    def resolve(f):
        p = phases[frames.index(f)]
        bag = {'profile': 'inventory', 'screen_size': [1920, 1440],
               'category': 0 if p == 'bag_equipment' else 3,
               'buttons': {name: {'present': True, 'usable': True, 'rect': rect}
                           for name, rect in {'分页:道具': [1400, 1300, 80, 40],
                                              mat: [1000, 400, 80, 40]}.items()}}
        return SimpleNamespace(node={'recipe':'item_info','card':'item_info','obtain':'obtain_method',
            'bag':'inventory','bag_equipment':'inventory','make':'craft_make','items':'craft_items','hud':'main_hud'}.get(p,'unknown'),
            mmml_view=(fact('hub_make') if p=='make' else synthetic_items_view() if p=='items' else
                       native_recipe(mat) if p=='recipe' else native_card(mat) if p=='card' else
                       native_obtain(mat) if p=='obtain' else bag if p in {'bag', 'bag_equipment'} else None),
            stack_ready=p != 'unknown', stack_sampled_ts=999 if stale and index[0] > 0 else ticks[0]+.001)
    def click(x, y):
        clicks.append((x,y))
        index[0] = min(index[0]+1, len(frames)-1)
        return True
    def sleep(n):
        ticks[0] += n
    return dict(grab=lambda: frames[index[0]], do_click=click, resolve=resolve,
        sleep_fn=sleep, now_fn=lambda:ticks[0]), clicks


def test_first_recipe_material_then_obtain_source_and_deferred_completion(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['recipe','card','obtain','hud'])
    issued = []
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True,
        on_action_issued=lambda:issued.append(True), **args)
    assert result.status == 'action_pending' and result.action_issued
    assert len(clicks) == 3 and issued == [True]
    assert flow._visits == {'獨角仙': 1}


def test_observed_inventory_uses_inventory_icon_and_still_recognizes_card(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    flow._visits['滴答螢火蟲'] = 1
    args, clicks = harness(monkeypatch, ['hud','bag','card','obtain','hud'], mat='滴答螢火蟲')
    targets = []
    def nav(target, **kw):
        targets.append(target.page)
        args['do_click'](1,2)
        return ExecuteResult(True,'page_matched')
    monkeypatch.setattr(ui_act, 'prepare_to', nav)
    result = flow.execute_insect_obtain(mat='滴答螢火蟲', items={'滴答螢火蟲': 1}, defer_completion=True, **args)
    assert result.status == 'action_pending' and targets == ['inventory']
    assert len(clicks) == 4 and flow._visits['滴答螢火蟲'] == 2


def test_inventory_tab_then_native_material_and_obtain(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    material_xy = sense.material_xy
    args, clicks = harness(monkeypatch, ['bag_equipment', 'bag', 'card', 'obtain', 'hud'])
    monkeypatch.setattr(sense, 'material_xy', material_xy)
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args)
    assert result.status == 'action_pending' and result.action_issued
    assert clicks == [(1440, 1320), (1040, 420), (10, 20), (10, 20)]
    assert flow._visits == {'獨角仙': 1}


def test_unconfirmed_native_inventory_category_does_not_repeat_tab_click(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['bag_equipment', 'bag_equipment'])
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args)
    assert result.status == 'insect_refresh_unknown' and not result.action_issued
    assert clicks == [(1440, 1320)]
    assert flow._entry_after['虫料入口:獨角仙:道具'][0] == 'bag_props'


def test_old_stack_after_material_click_does_not_click_next_or_reset_stage(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['recipe','card','obtain'], stale=True)
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args)
    assert result.status == 'insect_refresh_unknown' and len(clicks) == 1
    assert not flow._visits


def test_source_callback_exception_retains_issued_input_and_second_visit(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['obtain','hud'])
    def callback():
        raise RuntimeError('pause after dispatch')
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True,
        on_action_issued=callback, **args)
    assert result.status == 'error' and result.action_issued and len(clicks) == 1
    assert flow._visits == {'獨角仙': 1} and '獨角仙' in flow._source_after


def test_first_visit_navigates_make_and_visible_recipe_without_crafting(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['hud','make','items','recipe','card','obtain','hud'])
    targets = []
    def nav(target, **kw):
        targets.append(target.page)
        args['do_click'](1,2)
        return ExecuteResult(True,'page_matched')
    monkeypatch.setattr(ui_act, 'prepare_to', nav)
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args)
    assert result.status == 'action_pending' and targets == ['craft_make']
    assert len(clicks) == 6


def test_pause_before_entry_does_not_input_or_change_visit(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: True)
    args, clicks = harness(monkeypatch, ['obtain','hud'])
    assert flow.execute_insect_obtain(mat='獨角仙', **args).status == 'cancel'
    assert not clicks and not flow._visits


def test_unknown_or_wrong_material_never_clicks_obtain_row(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['unknown'])
    args['resolve'] = lambda f: SimpleNamespace(node='obtain_method', stack_ready=True, stack_sampled_ts=1001)
    result = flow.execute_insect_obtain(mat='獨角仙', **args)
    assert result.status == 'insect_material_unknown' and not clicks


@pytest.mark.parametrize('message,issued', [('after mouse down', True), ('click_focus_lost', False)])
def test_source_input_exception_only_refunds_proven_before_down_refusal(monkeypatch, message, issued):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, _ = harness(monkeypatch, ['obtain'])
    def click(x,y):
        raise RuntimeError(message)
    args['do_click'] = click
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args)
    assert result.status == 'error' and result.action_issued == issued
    assert bool(flow._visits) == issued


def test_unverified_source_inputs_keep_budget_across_calls_and_material_plan_changes(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['obtain'])
    for _ in range(2):
        assert flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args).action_issued
    result = flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args)
    assert result.status == 'need_verify' and len(clicks) == 2
    assert flow._visits == {'獨角仙': 2}




def test_hiding_insect_entry_keeps_other_methods_unusable():
    original = image('beetle_obtain')
    config = json.loads((ROOT / 'knowledge/templates/insect_obtain/catalog.json').read_text(encoding='utf-8'))
    x,y,w,h = config['rows']['insect_entry']['crop_client_px']
    original[y:y+h,x:x+w] = 0
    assert sense.phase(original,'獨角仙',memory_view=native_obtain('獨角仙')) == 'obtain'
    fact=native_obtain('獨角仙');fact['buttons']['昆蟲採集']['usable']=False
    assert sense.locate(original,'insect_entry',memory_view=fact) is None


def test_pause_new_start_reset_of_shared_gates_cannot_bypass_source_budget(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['obtain'])
    for _ in range(2):
        reset_stage_gates_for_tests()
        assert flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args).action_issued
    reset_stage_gates_for_tests()
    assert flow.execute_insect_obtain(mat='獨角仙', defer_completion=True, **args).status == 'need_verify'
    assert len(clicks) == 2


def test_reset_of_shared_gates_cannot_bypass_unverified_material_entry(monkeypatch):
    from mm_assist.life_execute import ui_act
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    args, clicks = harness(monkeypatch, ['recipe'])
    for _ in range(2):
        reset_stage_gates_for_tests()
        assert flow.execute_insect_obtain(mat='獨角仙', **args).status == 'insect_refresh_unknown'
    reset_stage_gates_for_tests()
    assert flow.execute_insect_obtain(mat='獨角仙', **args).status == 'need_verify'
    assert len(clicks) == 2
