from native_geometry import fixture_sha256, synthetic_frame
import json
from dataclasses import replace

import pytest

from mm_assist.config import ROOT
from mm_assist.life_plan import planner, controller
from mm_assist.life_plan.elixir_reserve import FOOD_GOALS
from mm_assist.life_plan.recipes import LIFE_TRAINING_LEVEL_CAPS, SKILL_GATHER
from mm_assist.life_plan.types import LifeSnapshot, PlanItem, SkillGrowth, ExecuteResult
from mm_assist.perception.item_sense import items_for_skill, locate_skill_item

TARGETS = {'合金鋼錠': 100, '高級木材': 100, '木材+': 300, '高級布料': 100, '淨淨蘑菇汁液': 150,
           '高級混合強化秘藥(山崩)': 100, '卓越繃帶': 100,
           '增幅蘑菇汁液': 150, '箭花': 250, '血紅藥草': 250, '滴答螢火蟲': 250, '獨角仙': 250, **FOOD_GOALS}
FISH = PlanItem('old1', 'gather', '练采集 東側城牆釣魚場', skill='釣魚',
    recipe='東側城牆釣魚場', detail='東側城牆釣魚場', gather_mode='skill')
WOODCUT = PlanItem('old1', 'gather', '练采集 甲胄樹', skill='伐木',
    recipe='甲胄樹', detail='甲胄樹', gather_mode='skill')


@pytest.fixture(autouse=True)
def isolated():
    controller.reset_controller_for_tests()
    yield
    controller.reset_controller_for_tests()


def snap():
    return LifeSnapshot(ok=True, items=TARGETS, taken_at=1000)


@pytest.mark.parametrize('skill,detail', [
    ('日常採集', '蜘蛛網'),
    ('伐木', '甲胄樹'), ('剪羊毛', '捲毛羊'), ('採礦', '銀礦脈'),
    ('採集藥草', '增幅蘑菇'), ('昆蟲採集', '荒蕪的昆蟲群'),
])
def test_capped_training_even_as_held_target_with_priority(skill, detail):
    s = at_cap(skill)
    held = replace(WOODCUT, skill=skill, detail=detail, recipe=detail)
    counts = {name: 10 for name, _ in SKILL_GATHER if name != skill}
    assert planner.training_item(s, counts).skill != skill
    plan = planner.plan_life(s, training_counts=counts, training_target=held)
    assert len(plan) == 10 and all(p.skill != skill for p in plan)


def at_cap(skill):
    return replace(snap(), skills=(SkillGrowth(skill, LIFE_TRAINING_LEVEL_CAPS[skill], 0),))


@pytest.mark.parametrize('operation,skill,detail,material_name,material_detail', [
    ('refresh', '日常採集', '蜘蛛網', '裝水的瓶子', '水井'),
    ('top_up', '伐木', '甲胄樹', '原木', '樹木'),
    ('resume', '剪羊毛', '捲毛羊', '羊毛', '羊'),
    ('refresh', '採礦', '銀礦脈', '煤炭', '煤炭礦脈'),
    ('top_up', '採集藥草', '淨淨蘑菇', '淨淨蘑菇', '淨淨蘑菇'),
    ('refresh', '採集藥草', '淨淨蘑菇', '淨淨蘑菇', '淨淨蘑菇'),
    ('resume', '採集藥草', '淨淨蘑菇', '淨淨蘑菇', '淨淨蘑菇'),
    ('resume', '昆蟲採集', '冰冷的光群', '滴答螢火蟲', '獲得方法'),
])
def test_unissued_capped_training_filtered_but_material_gather_kept(
        operation, skill, detail, material_name, material_detail):
    controller.start_life(snapshot=snap(), now=1000)
    state = controller._STATE
    training = replace(WOODCUT, skill=skill, detail=detail, recipe=detail)
    material = replace(training, id='old2', detail=material_detail, recipe=material_name,
                       gather_mode='process_mat')
    keep = state.queue[0]
    state.queue = [training, material, keep]
    state.current = training
    capped = at_cap(skill)
    state.snapshot = capped
    if operation == 'refresh':
        state.replan_requested = True
        controller._rebuild_waiting(state, capped)
    elif operation == 'top_up':
        controller._top_up(state, capped)
    else:
        controller.pause_life()
        controller.resume_life(now=1001)
    assert training.id not in {p.id for p in state.queue}
    assert material in state.queue and keep in state.queue
    assert all(p.skill != skill or p.gather_mode != 'skill' for p in state.queue)


@pytest.mark.parametrize('pending_kind,skill,detail', [
    ('action', '日常採集', '蜘蛛網'), ('legacy_gather', '日常採集', '蜘蛛網'),
    ('action', '伐木', '甲胄樹'), ('action', '剪羊毛', '捲毛羊'),
    ('action', '採礦', '銀礦脈'), ('action', '採集藥草', '增幅蘑菇'),
    ('action', '昆蟲採集', '荒蕪的昆蟲群'),
])
def test_issued_training_remains_pinned_without_extending_batch(monkeypatch, pending_kind, skill, detail):
    controller.start_life(snapshot=snap(), now=1000)
    state = controller._STATE
    item = replace(WOODCUT, skill=skill, detail=detail, recipe=detail)
    state.queue = [item, replace(item, id='old2')]
    state.current = item
    if pending_kind == 'action':
        controller.wait_action_completion(item.id, 1000, ExecuteResult(True, 'done'), actions_complete=True)
    else:
        controller.mark_gather_pending(item.id, 1000, saw_busy=True)
    capped = at_cap(skill)
    state.snapshot = capped
    controller.pause_life()
    st = controller.resume_life(now=1001)
    assert st.current.id == item.id
    assert [p.id for p in st.queue] == [item.id]
    controller._top_up(state, capped)
    assert [p.id for p in state.queue if p.skill == skill] == [item.id]
    st = controller.acknowledge_done(item.id, now=1002)
    assert all(p.skill != skill for p in st.queue)


def test_fishing_excluded_even_if_lowest_level_or_held_target():
    s = replace(snap(), skills=(SkillGrowth('釣魚', 1, 0),))
    assert len(SKILL_GATHER) == 8 and all(skill != '釣魚' for skill, _ in SKILL_GATHER)
    assert all(p.skill != '釣魚' for p in planner.plan_life(s, training_target=FISH))
    from mm_assist.life_plan.live_test import scenarios
    assert 'train:東側城牆釣魚場' not in scenarios()


@pytest.mark.parametrize('operation', ['refresh', 'top_up', 'resume'])
def test_unissued_old_fishing_removed_from_remaining_queue(monkeypatch, operation):
    controller.start_life(snapshot=snap(), now=1000)
    state = controller._STATE
    keep = state.queue[0]
    state.queue = [FISH, keep]
    state.current = FISH
    if operation == 'refresh':
        state.replan_requested = True
        controller._rebuild_waiting(state, snap())
    elif operation == 'top_up':
        controller._top_up(state, snap())
    else:
        controller.pause_life()
        controller.resume_life(now=1001)
    assert state.queue and all(p.skill != '釣魚' for p in state.queue)
    assert keep.id in {p.id for p in state.queue}
    assert state.current.skill != '釣魚'


def test_issued_fishing_fact_remains_until_completion_not_replayed(monkeypatch):
    controller.start_life(snapshot=snap(), now=1000)
    state = controller._STATE
    state.queue = [FISH, replace(FISH, id='old2')]
    state.current = FISH
    controller.wait_action_completion(FISH.id, 1000, ExecuteResult(True, 'done'), actions_complete=True)
    controller.pause_life()
    st = controller.resume_life(now=1001)
    assert st.current.id == FISH.id and st.pending_action.item_id == FISH.id
    assert [p.id for p in st.queue] == [FISH.id]
    st = controller.acknowledge_done(FISH.id, now=1002)
    assert not st.queue and st.refresh_requested
    monkeypatch.setattr(controller, 'take_snapshot', lambda **k: replace(snap(), taken_at=k['now']))
    st = controller.tick_facility_progress(now=1003)
    assert st.queue and all(p.skill != '釣魚' for p in st.queue)


def test_legacy_issued_fishing_remains_pinned_across_resume():
    controller.start_life(snapshot=snap(), now=1000)
    state = controller._STATE
    keep = state.queue[0]
    state.queue = [keep, FISH, replace(FISH, id='old2')]
    controller.mark_gather_pending(FISH.id, 1000, saw_busy=True)
    controller.pause_life()
    st = controller.resume_life(now=1001)
    assert st.gather_pending_id == FISH.id and st.current.id == FISH.id
    assert [p.id for p in st.queue] == [keep.id, FISH.id]
    state.replan_requested = True
    controller._rebuild_waiting(state, snap())
    assert state.current.id == FISH.id and state.gather_pending_busy


READY = [
    ('伐木', 'woodcut', '幽暮樹', 25),
    ('採礦', 'mine', '銀礦脈', 25),
    ('採集藥草', 'herb', '傷痕花', 20),
    ('採集藥草', 'herb', '增幅蘑菇', 25),
    ('剪羊毛', 'shear', '烏雲羊', 25),
    ('昆蟲採集', 'insect', '荒蕪的昆蟲群', 20),
]


@pytest.mark.parametrize('skill,sid,name,level', READY)
def test_upgrade_levels_unknown_baseline_and_live_precondition(skill, sid, name, level):
    from mm_assist.life_plan.live_test import scenarios, precondition
    counts = {s: 1 for s, _ in SKILL_GATHER if s != skill}
    candidate = PlanItem('new', 'gather', name, skill=skill, detail=name,
                         recipe=name, gather_mode='skill')
    for known in (None, level - 1, level):
        s = replace(snap(), skills=() if known is None else (SkillGrowth(skill, known, 0),))
        automatic = planner.training_item(s, counts)
        assert automatic.skill == skill
        assert planner.training_target_allowed(candidate, s) == (known == level)
        planned = planner.plan_life(s, training_counts=counts, training_target=candidate)
        expected = automatic.detail
        assert len(planned) == 10 and all((p.skill, p.detail) == (skill, expected) for p in planned)
        assert f'train:{name}' in scenarios()
        assert precondition(scenarios()[f'train:{name}'], s) == (
            '' if known == level else 'training_level_unverified')


@pytest.mark.parametrize('skill,sid,name,level', READY)
def test_ready_original_crop_hash_and_wrong_page(skill, sid, name, level):
    from synthetic_skill_facts import listing as native_list
    path = ROOT / f'knowledge/templates/items/{sid}/{name}.png'
    meta = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
    source = ROOT / meta['source_frame']
    assert meta['min_level'] == level and meta['status'] == 'ready'
    assert fixture_sha256(source) == meta['source_sha256']
    assert fixture_sha256(path) == meta['template_sha256']
    frame = synthetic_frame(source)
    out = locate_skill_item(frame, skill_id=sid, name=name, memory_view=native_list(frame, sid, name, point=(1280, meta['client_px']['y'] + 55)))
    assert out['ok'] and out['src'] in {'memory'}
    x, y = out['click_client']
    assert 1180 <= x <= 1360 and meta['client_px']['y'] <= y <= meta['client_px']['y'] + 110
    absent = frame.copy()
    row_y = meta['client_px']['y']
    absent[row_y - 20:row_y + 120, 1050:1810] = 0
    assert not locate_skill_item(absent, skill_id=sid, name=name, memory_view={**native_list(absent, sid, name, point=(1280, meta['client_px']['y'] + 55)), 'buttons': {}})['ok']
    wrong_sid = 'herb' if sid == 'mine' else 'mine'
    wrong = synthetic_frame(ROOT / f'tests/fixtures/process_stance/{wrong_sid}_list_updated_20261005.png')
    assert not locate_skill_item(wrong, skill_id=sid, name=name, memory_view=native_list(wrong, wrong_sid, name))['ok']


@pytest.mark.parametrize('sid,name', [('herb', '增幅蘑菇')])
def test_native_unavailable_training_row_never_provides_click(sid, name, monkeypatch):
    from synthetic_skill_facts import listing as native_list
    frame = synthetic_frame(ROOT / 'tests/fixtures/process_stance/herb_list_updated_20261005.png')
    monkeypatch.setattr('mm_assist.platform.match.match_template', lambda *a, **k: pytest.fail('gray asset reached matching'))
    out = locate_skill_item(frame, skill_id=sid, name=name, memory_view={**native_list(frame, sid, name, point=(1280, 760)), 'buttons': {name: {'present': True, 'usable': False, 'rect': [1200, 700, 160, 48]}}})
    assert not out['ok'] and out['error'] == 'not_available'
    assert 'click_client' not in out


@pytest.mark.parametrize('sid,name', [('woodcut', '甲胄樹'), ('mine', '白銅礦脈'), ('herb', '淨淨蘑菇'), ('shear', '捲毛羊'), ('insect', '冰冷的光群')])
def test_existing_items_still_locate_on_new_list_frames(sid, name):
    from synthetic_skill_facts import listing as native_list
    frame = synthetic_frame(ROOT / f'tests/fixtures/process_stance/{sid}_list_updated_20261005.png')
    out = locate_skill_item(frame, skill_id=sid, name=name, memory_view=native_list(frame, sid, name, point=(1280, 760)))
    assert out['ok'] and out['name'] == name


def test_mining_silver_level_gate_in_standalone_and_automatic_training():
    from mm_assist.life_plan.live_test import scenarios, precondition

    counts = {s: 1 for s, _ in SKILL_GATHER if s != '採礦'}
    for level in (24, 25, 26):
        s = replace(snap(), skills=(SkillGrowth('採礦', level, 0),))
        assert precondition(scenarios()['train:銀礦脈'], s) == (
            '' if level >= 25 else 'training_level_unverified')
        assert precondition(scenarios()['train:白銅礦脈'], s) == ''
        expected = '隕鐵礦脈'
        assert planner.training_item(s, counts).detail == expected
        assert all(p.skill == '採礦' and p.detail == expected
                   for p in planner.plan_life(s, training_counts=counts))


@pytest.mark.parametrize('initial_level', [24, 25])
def test_mining_level_change_preserves_batch_and_promotes_next_batch(initial_level):
    def mining_snap(level):
        return replace(snap(), skills=tuple(
            SkillGrowth(skill, level if skill == '採礦' else 30, 0)
            for skill, _ in SKILL_GATHER))
    controller.start_life(snapshot=mining_snap(initial_level), now=1000)
    for item in list(controller._STATE.queue)[:7]:
        controller.acknowledge_done(item.id, now=1001)
    state = controller._STATE
    assert all(p.skill == '採礦' for p in state.queue)
    remaining_target = state.queue[0].detail
    remaining_ids = [p.id for p in state.queue]
    fresh = mining_snap(26)
    state.replan_requested = True
    controller._rebuild_waiting(state, fresh)
    assert [p.id for p in state.queue] == remaining_ids and len(state.queue) == 3
    assert all(p.detail == remaining_target for p in state.queue)
    new = controller.start_life(snapshot=fresh, now=1002)
    assert len(new.queue) == 10 and all(p.skill == '採礦' and p.detail == '隕鐵礦脈' for p in new.queue)


@pytest.mark.parametrize('level,expected', [
    (None, '淨淨蘑菇'), (19, '淨淨蘑菇'), (20, '傷痕花'),
    (24, '傷痕花'), (25, '增幅蘑菇'), (26, '增幅蘑菇'),
])
def test_herb_tier_gates_in_standalone_and_automatic_training(level, expected):
    from mm_assist.life_plan.live_test import scenarios, precondition

    counts = {s: 1 for s, _ in SKILL_GATHER if s != '採集藥草'}
    s = replace(snap(), skills=() if level is None else (SkillGrowth('採集藥草', level, 0),))
    assert precondition(scenarios()[f'train:{expected}'], s) == ''
    for detail, threshold in [('傷痕花', 20), ('增幅蘑菇', 25)]:
        assert precondition(scenarios()[f'train:{detail}'], s) == (
            '' if level is not None and level >= threshold else 'training_level_unverified')
    assert planner.training_item(s, counts).detail == '柔柔蘑菇'
    assert all(p.skill == '採集藥草' and p.detail == '柔柔蘑菇'
               for p in planner.plan_life(s, training_counts=counts))


@pytest.mark.parametrize('initial_level', [19, 24, 25])
def test_herb_level_change_preserves_batch_and_promotes_next_batch(initial_level):
    def herb_snap(level):
        return replace(snap(), skills=tuple(
            SkillGrowth(skill, level if skill == '採集藥草' else 30, 0)
            for skill, _ in SKILL_GATHER))
    controller.start_life(snapshot=herb_snap(initial_level), now=1000)
    for item in list(controller._STATE.queue)[:7]:
        controller.acknowledge_done(item.id, now=1001)
    state = controller._STATE
    assert all(p.skill == '採集藥草' for p in state.queue)
    remaining_target = state.queue[0].detail
    remaining_ids = [p.id for p in state.queue]
    fresh = herb_snap(26)
    state.replan_requested = True
    controller._rebuild_waiting(state, fresh)
    assert [p.id for p in state.queue] == remaining_ids and len(state.queue) == 3
    assert all(p.detail == remaining_target for p in state.queue)
    new = controller.start_life(snapshot=fresh, now=1002)
    assert len(new.queue) == 10 and all(p.skill == '採集藥草' and p.detail == '柔柔蘑菇' for p in new.queue)








@pytest.mark.parametrize('skill,sid,details,materials', [
    ('日常採集', 'daily', ('蜘蛛網',), (('裝水的瓶子', '水井'),)),
    ('伐木', 'woodcut', ('甲胄樹', '幽暮樹'), (('原木', '樹木'), ('高級原木', '成材樹'))),
    ('剪羊毛', 'shear', ('捲毛羊', '烏雲羊'), (('羊毛', '羊'), ('高級羊毛', '捲毛羊'))),
    ('採礦', 'mine', ('白銅礦脈', '銀礦脈'), (('鐵礦石', '鐵礦脈'), ('煤炭', '煤炭礦脈'))),
    ('採集藥草', 'herb', ('淨淨蘑菇', '傷痕花', '增幅蘑菇'),
     (('淨淨蘑菇', '淨淨蘑菇'), ('增幅蘑菇', '增幅蘑菇'), ('箭花', '箭花'))),
    ('昆蟲採集', 'insect', ('冰冷的光群', '荒蕪的昆蟲群'), ()),
])
def test_catalog_standalone_training_and_material_routes_retained(
        monkeypatch, skill, sid, details, materials):
    from mm_assist.life_plan.execute import try_execute
    from mm_assist.life_plan.live_test import scenarios, precondition

    assert all(detail in items_for_skill(sid) for detail in details)
    assert fixture_sha256(ROOT/f'knowledge/templates/items/{sid}/{details[-1]}.png')
    skills = tuple(SkillGrowth(name, 26 if name == skill else 30, 0) for name, _ in SKILL_GATHER)
    plan = planner.plan_life(replace(snap(), skills=skills))
    assert plan and all(p.skill == skill for p in plan)
    calls = []
    monkeypatch.setattr('mm_assist.life_execute.skill_nearby.execute_skill_nearby',
                        lambda *a, **k: calls.append(k) or ExecuteResult(True, 'done'))
    monkeypatch.setattr('mm_assist.life_execute.herb_mushroom.execute_skill_nearby',
                        lambda *a, **k: calls.append(k) or ExecuteResult(True, 'done'))
    for detail in details:
        item = scenarios()[f'train:{detail}']
        assert item.skill == skill
        assert precondition(item, replace(snap(), skills=(SkillGrowth(skill, 26, 0),))) == ''
        assert try_execute(item).ok
        assert (calls[-1]['skill_id'], calls[-1]['item_name']) == (sid, detail)
    material_calls = []
    monkeypatch.setattr('mm_assist.life_execute.menu_gather.execute_menu_gather',
                        lambda *a, **k: material_calls.append(k) or ExecuteResult(True, 'done'))
    for material, detail in materials:
        assert try_execute(scenarios()[f'gather:{material}'], items={'空瓶': 1}).ok
        assert (material_calls[-1]['mat'], material_calls[-1]['skill'], material_calls[-1]['detail']) == (material, skill, detail)
        assert material_calls[-1]['native_only'] is True
    assert len(material_calls) == len(materials)


def test_original_woodcut_frame_correct_row_and_absent_negative():
    from synthetic_skill_facts import listing as native_list
    frame = synthetic_frame(ROOT / 'tests/fixtures/process_stance/woodcut_list_twilight_tree.png')
    out = locate_skill_item(frame, skill_id='woodcut', name='幽暮樹', memory_view=native_list(frame, 'woodcut', '幽暮樹', point=(1280, 1340)))
    assert out['ok'] and out['src'] == 'memory'
    x, y = out['click_client']
    assert 1180 <= x <= 1320 and 1300 <= y <= 1380
    absent = frame.copy()
    absent[1260:1410, 1050:1810] = 0
    missing = locate_skill_item(absent, skill_id='woodcut', name='幽暮樹', memory_view={**native_list(absent, 'woodcut', '幽暮樹', point=(1280, 1340)), 'buttons': {}})
    assert not missing['ok'] and 'click_client' not in missing
