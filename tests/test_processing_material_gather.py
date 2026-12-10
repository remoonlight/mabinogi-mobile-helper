from mm_assist.life_execute.ui_logic import UiTarget
import copy
import time
from types import SimpleNamespace

import pytest

from mm_assist.life_execute import obtain_gather, ui_act, ui_logic, ui_nav
from mm_assist.life_plan import acquisition, bar_ui, planner, recipes
from mm_assist.life_plan.elixir_reserve import CRYSTAL_VARIANTS
from mm_assist.life_plan.types import ExecuteResult, LifeSnapshot


MATERIALS = ('茶葉', '雞蛋', '牛奶', '魔力藥草', '黏土', '高級羊毛+', *CRYSTAL_VARIANTS.values())
CROPS = ('小麥', '稻米', '馬鈴薯', '洋蔥', '南瓜')
FRAME = SimpleNamespace(shape=(1440, 1920, 3), size=1920*1440*3)


@pytest.fixture(autouse=True)
def no_image_recognition(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('unexpected image recognition')
    monkeypatch.setattr(ui_nav, '_match', forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)


def button(usable=True):
    return {'present': True, 'usable': usable, 'rect': [100, 200, 80, 40]}


def source_fact(name):
    label={'魔力藥草':'採集藥草','黏土':'鋤地','高級羊毛+':'剪羊毛'}.get(name,
        '昆蟲採集' if name in CRYSTAL_VARIANTS.values() else '日常採集')
    return {'profile': 'obtain', 'item_name': name, 'screen_size': [1920, 1440],
            'buttons': {label: button()}}


def test_current_reserve_list_and_acquisition_cover_food_and_all_crystal_insects():
    routes = acquisition.acquisition_plan({})
    gathered = {row['name'] for row in routes['gather']}
    assert set((*MATERIALS, *CROPS)) <= gathered
    assert not set(MATERIALS) & {row['name'] for row in routes['manual_materials']}
    text = bar_ui.format_need_items(status=True, have={})
    totals = {name: want for name, _, want in recipes.display_need_totals({}, planner.necessary_desired({}))}
    for name in (*MATERIALS, *CROPS):
        assert f'{name} 0/{totals[name]}' in text
    assert {'黏土', '魔力藥草', '高級羊毛+'} <= gathered
    assert '糖' in {row['name'] for row in routes['manual_materials']}
    for name, (facility, recipe) in recipes.PROCESS_GATHER_SOURCES.items():
        assert name in recipes.RECIPES[recipe].inputs
        assert facility == recipes.RECIPES[recipe].facility


@pytest.mark.parametrize('name', (*MATERIALS, *CROPS))
def test_actual_reserve_shortage_schedules_material_before_training_without_fake_stock(name):
    have = {raw: 100000 for raw in recipes.GATHER_NODE}
    have.update({'合金鋼錠': 100, '高級木材': 100, '高級布料': 100,
                 '高級混合強化秘藥(山崩)': 40})
    have[name] = 0
    before = copy.deepcopy(have)
    snap = LifeSnapshot(ok=True, items=have, facility_slot_caps={})
    plan = planner.plan_life(snap)
    assert plan and all(item.recipe == name and item.gather_mode == 'process_mat' for item in plan)
    assert len(plan) == 10
    assert have == before
    have[name] = 100000
    assert not any(item.recipe == name and item.gather_mode == 'process_mat'
                   for item in planner.plan_life(snap))


@pytest.mark.parametrize('name', ('茶葉', '雞蛋', '牛奶', '小麥', '稻米'))
def test_food_free_slot_shortage_uses_registered_raw_material(name):
    recipe = next(row for row in recipes.RECIPES.values() if row.facility == 'food' and name in row.inputs)
    have = {**recipe.inputs, name: 0}
    needs = planner._slot_material_needs('food', 1, have, have, {recipe.output: recipe.output_n})
    assert needs == {name: recipe.inputs[name]}


@pytest.mark.parametrize('name', tuple(recipes.PROCESS_GATHER_SOURCES))
def test_native_material_route_uses_exact_recipe_card_and_obtain_controls(name):
    facility, recipe = recipes.PROCESS_GATHER_SOURCES[name]
    stages = (
        (f'facility:{facility}', {'facility': facility, 'buttons': {}, 'named_buttons': {recipe: button()}}),
        (f'facility:{facility}:{recipe}', {'profile': 'recipe', 'facility': facility,
                                         'texts': [recipe], 'buttons': {f'材料:{name}': button()}}),
        (f'item_info:{name}', {'profile': 'item_card', 'item_name': name,
                             'buttons': {'獲得方法': button()}}),
    )
    for node, fact in stages:
        fact['screen_size'] = [1920, 1440]
        edge = ui_nav._sap_hops(node, 'obtain_method', root=None, material=name)[0]
        assert ui_nav.locate_edge(edge, FRAME, memory_view=fact) == (140, 220)
        assert ui_nav.locate_edge(edge, FRAME) is None
        wrong = {**fact, 'profile': 'skill'}
        assert ui_nav.locate_edge(edge, FRAME, memory_view=wrong) is None
        if fact.get('profile') == 'recipe':
            assert ui_nav.locate_edge(edge, FRAME, memory_view={**fact, 'texts': ['錯誤配方']}) is None
    wrong_recipe = ui_nav._sap_hops(f'facility:{facility}:錯誤配方', 'obtain_method', root=None, material=name)
    assert not any(edge.get('material_label') for edge in wrong_recipe)


@pytest.mark.parametrize('name', tuple(recipes.PROCESS_GATHER_SOURCES))
def test_registered_recipe_material_executor_uses_verified_obtain_once(monkeypatch, name):
    nav, clicks, issued, reads = [], [], [], []
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda target, **kw:
                        nav.append((target.page, target.facility, target.item_name, kw.get('native_only'))) or ExecuteResult(True, 'at_node'))
    def resolve(frame, **kw):
        reads.append(kw.get('native_only'))
        return SimpleNamespace(node=f'obtain_method:{name}', stack_ready=True,
                               stack_sampled_ts=time.time(), mmml_view=source_fact(name))
    monkeypatch.setattr(ui_logic, 'resolve_navigation', resolve)
    result = obtain_gather.execute_obtain_gather(mat=name, items={}, grab=lambda: FRAME,
                                do_click=lambda x, y: clicks.append((x, y)) or True,
                                on_action_issued=lambda: issued.append(True), defer_completion=True, native_only=True)
    facility, recipe = recipes.PROCESS_GATHER_SOURCES[name]
    assert nav == [('facility_recipe', facility, recipe, True), ('obtain_method', facility, name, True)]
    assert reads == [True]
    assert clicks == [(140, 220)] and issued == [True]
    assert result.status == 'action_pending' and result.action_issued and not result.ok


@pytest.mark.parametrize('fault', ('wrong_item', 'wrong_profile', 'disabled', 'missing', 'ambiguous', 'stale'))
def test_material_source_without_current_unique_usable_native_control_never_clicks(monkeypatch, fault):
    stamp = 1700000000.0
    monkeypatch.setattr(obtain_gather, 'time', SimpleNamespace(time=lambda: stamp, monotonic=lambda: 0.0))
    name = '牛奶'
    fact = source_fact(name)
    if fault == 'wrong_item': fact['item_name'] = '雞蛋'
    if fault == 'wrong_profile': fact['profile'] = 'item_card'
    if fault == 'disabled': fact['buttons']['日常採集']['usable'] = False
    if fault == 'missing': fact['buttons'].clear()
    if fault == 'ambiguous': fact['buttons']['收割'] = button()
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **kw: ExecuteResult(True, 'at_node'))
    reads = []
    def resolve(frame, **kw):
        reads.append(kw.get('native_only'))
        return SimpleNamespace(node=f'obtain_method:{name}', stack_ready=True,
                               stack_sampled_ts=stamp - (10 if fault == 'stale' else 0),
                               mmml_view=fact)
    monkeypatch.setattr(ui_logic, 'resolve_navigation', resolve)
    result = obtain_gather.execute_obtain_gather(mat=name, grab=lambda: FRAME,
        do_click=lambda *a: pytest.fail('unsafe input'), native_only=True, sleep_fn=lambda _: None)
    assert result.status == ('need_verify' if fault == 'stale' else 'gather_source_missing')
    assert reads == [True] * (20 if fault == 'stale' else 1)
    assert not result.action_issued


def test_crystal_insect_refuses_other_gathering_skill(monkeypatch):
    name = next(iter(CRYSTAL_VARIANTS.values()))
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **kw: ExecuteResult(True, 'at_node'))
    fact = source_fact(name)
    fact['buttons'] = {'伐木': button()}
    monkeypatch.setattr(ui_logic, 'resolve_navigation', lambda frame, **kw:
                        SimpleNamespace(node=f'obtain_method:{name}', stack_ready=True,
                                        stack_sampled_ts=time.time(), mmml_view=fact))
    result = obtain_gather.execute_obtain_gather(mat=name, grab=lambda: FRAME,
                                               do_click=lambda *a: pytest.fail('wrong gathering skill'), native_only=True)
    assert result.status == 'gather_source_missing'


@pytest.mark.parametrize('name', tuple(recipes.PROCESS_GATHER_SOURCES))
def test_material_navigation_engine_reaches_obtain_through_native_recipe_and_card(monkeypatch, name):
    facility, recipe = recipes.PROCESS_GATHER_SOURCES[name]
    nodes = [f'facility:{facility}:{recipe}', f'item_info:{name}', f'obtain_method:{name}']
    facts = [
        {'profile': 'recipe', 'facility': facility, 'texts': [recipe],
         'buttons': {f'材料:{name}': button()}},
        {'profile': 'item_card', 'item_name': name, 'buttons': {'獲得方法': button()}},
        source_fact(name),
    ]
    for fact in facts:
        fact['screen_size'] = [1920, 1440]
    stage, clicks = 0, []

    def resolve(frame):
        return ui_logic.UiWhere(nodes[stage], 1, 0, 0, 'fixture', stack_ready=True,
                                stack_sampled_ts=time.time(), mmml_view=facts[stage])

    def click(x, y):
        nonlocal stage
        clicks.append((x, y))
        stage += 1
        return True

    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    ui_nav.reset_edge_memo_for_tests()
    result = ui_nav.ensure_node(UiTarget('obtain_method', facility=facility, item_name=name), 
                                grab=lambda: FRAME, click=click, resolve=resolve,
                                sleep_fn=lambda _: None)
    assert result.ok and stage == 2 and clicks == [(140, 220)] * 2
