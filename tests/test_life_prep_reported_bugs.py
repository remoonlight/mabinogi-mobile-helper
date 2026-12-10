from dataclasses import replace

from mm_assist.life_plan.game_stop import ClientGeometry
from native_geometry import recorded_geometry
import pytest

from mm_assist.life_plan import bar_ui, controller, planner
from mm_assist.life_plan.types import LifeSnapshot, QueueSlot


def test_needs_have_one_row_per_name_with_total_quantity():
    have = dict(planner.necessary_desired({}), 箭花=249, 增幅蘑菇汁液=3,
                **{'高級混合強化秘藥(山崩)': 10},
                增幅蘑菇=13, 咻咻蘑菇=89, 強化秘藥乳化劑=24)
    st = controller.LifeController(snapshot=LifeSnapshot(ok=True, items=have, taken_at=1000))
    caption, left, right = bar_ui.format_life_needs_columns(st)
    rows = (left + '\n' + right).splitlines()
    names = [line.split(' ', 1)[0] for line in rows]
    assert len(names) == len(set(names))
    assert '箭花 249/250' in rows
    assert '增幅蘑菇 13/600' in rows
    assert '咻咻蘑菇 89/1200' in rows
    assert '強化秘藥乳化劑' in names
    assert '自行准备' not in left + right
    assert '紙' in names and '空瓶' in names
    assert '需自行准备：' not in bar_ui.format_life_needs_block(st)
    assert '读数时刻' in caption
    assert {'強化秘藥乳化劑 24/150（购买待核对）', '空瓶 0/60（购买待核对）', '紙 0/180（购买待核对）'} <= set(rows)


def test_total_demand_sums_shared_ingredients_and_intermediate_reserve():
    from mm_assist.life_plan.recipes import display_need_totals
    rows = display_need_totals({'煤炭': 5}, {'合金鋼錠': 3, '鋼錠': 3})
    totals = {name: (have, total) for name, have, total in rows}
    assert len(rows) == len(totals)
    assert totals['鋼錠'] == (0, 6)
    assert totals['煤炭'] == (5, 16)


def test_current_batch_keeps_p6_to_p10_on_material_and_facility_refresh(monkeypatch):
    controller.reset_controller_for_tests()
    old = LifeSnapshot(ok=True, items=planner.necessary_desired({}), taken_at=1000)
    st = controller.start_life(snapshot=old, now=1000)
    for p in st.queue[:5]:
        controller.acknowledge_done(p.id, now=1001)
    remaining = controller.get_controller().queue
    fresh = LifeSnapshot(ok=True, items={'原木': 100}, taken_at=1600,
                         facilities={'metal': tuple(QueueSlot('鋼錠', True) for _ in range(4))})
    monkeypatch.setattr(controller, 'take_snapshot', lambda **k: fresh)
    st = controller.tick_facility_progress(now=1600)
    assert [p.id for p in st.queue] == ['p6', 'p7', 'p8', 'p9', 'p10']
    assert st.queue == remaining and st.current.id == 'p6'
    assert '当前计划：p6 ' in bar_ui.format_life_plan_block(st)
    assert st.snapshot == old




def test_wrong_native_flower_detail_cannot_start_mushroom_gather(monkeypatch):
    from mm_assist.config import ROOT
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    frame = recorded_geometry(ROOT / 'tests/fixtures/ui_benchmark/herb_detail_scar_flower.png')
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record',
                        lambda **k: {'node': 'gather_detail:傷痕花', 'zh': '技能详情-傷痕花'})
    from synthetic_skill_facts import detail, resolver
    native_resolve = resolver([(frame, detail(frame, 'herb', '傷痕花'))])
    clicks = []
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇',
        grab=lambda: frame, do_click=lambda x, y: clicks.append((x, y)) or True,
        defer_completion=True, resolve=native_resolve)
    assert result.status == 'wrong_gather_detail' and not result.action_issued
    assert clicks == []


    assert native_resolve.reads and all(node == 'gather_detail:傷痕花' for node in native_resolve.reads)

def test_batch_end_waits_for_fresh_read_before_p11_to_p20(monkeypatch):
    controller.reset_controller_for_tests()
    snap = LifeSnapshot(ok=True, items=planner.necessary_desired({}), taken_at=1000)
    st = controller.start_life(snapshot=snap, now=1000)
    for n, p in enumerate(st.queue):
        st = controller.acknowledge_done(p.id, now=1001+n)
    assert st.running and st.current is None and st.queue == [] and st.refresh_requested
    calls = []
    def read(**kw):
        calls.append(kw)
        return replace(snap, taken_at=kw['now'])
    monkeypatch.setattr(controller, 'take_snapshot', read)
    st = controller.tick_facility_progress(now=1011)
    assert len(calls) == 1 and calls[0]['include_tools'] and calls[0]['include_skills']
    assert [p.id for p in st.queue] == [f'p{i}' for i in range(11, 21)]
    assert st.current.id == 'p11'
    controller.tick_facility_progress(now=1012)
    assert len(calls) == 1




@pytest.mark.parametrize('after_name', ['躲躲花', ''])
def test_wrong_or_unknown_detail_does_not_dispatch_nearby(monkeypatch, after_name):
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **k: {'node': 'gather_skill:herb', 'zh': '採集藥草'})
    monkeypatch.setattr('mm_assist.perception.item_sense.locate_skill_item', lambda *a, **k: {'ok': True, 'click_client': [1270, 760]})
    monkeypatch.setattr('mm_assist.perception.item_sense.locate_find_nearby', lambda *a, **k: {'ok': True, 'click_client': [750, 784]})
    clicks = []
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver

    def native_resolve(image):
        native = native_list(image, 'herb', '咻咻蘑菇', point=(1270, 760)) if not clicks else native_detail(image, 'herb', after_name) if after_name else None
        return resolver([(image, native)])(image)
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇', grab=lambda: ClientGeometry((1442, 1912)), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert clicks == [(1270, 760)]
    assert not result.action_issued and result.status == 'wrong_gather_detail'


def test_list_moving_between_captures_never_clicks_old_coordinate(monkeypatch):
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **k: {'node': 'gather_skill:herb', 'zh': '採集藥草'})
    from itertools import cycle
    hits = cycle([{'ok': True, 'click_client': [1270, 760]}, {'ok': True, 'click_client': [1270, 900]}])
    clicks = []
    from synthetic_skill_facts import listing as native_list, resolver

    def native_resolve(image):
        point = next(hits)['click_client']
        return resolver([(image, native_list(image, 'herb', '咻咻蘑菇', point=point))])(image)
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇', grab=lambda: ClientGeometry((1442, 1912)), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'item_list_moving' and (not result.action_issued)
    assert clicks == []


def test_failed_batch_read_does_not_rearm_or_use_old_snapshot(monkeypatch):
    controller.reset_controller_for_tests()
    snap = LifeSnapshot(ok=True, items=planner.necessary_desired({}), taken_at=1000)
    st = controller.start_life(snapshot=snap, now=1000)
    for n, p in enumerate(st.queue):
        controller.acknowledge_done(p.id, now=1001+n)
    calls = []
    monkeypatch.setattr(controller, 'take_snapshot', lambda **k:
        calls.append(k) or LifeSnapshot(ok=False, error='test_unreadable', taken_at=k['now']))
    failed = controller.tick_facility_progress(now=1011)
    assert failed.batch_refresh_pending and failed.current is None and failed.running
    controller.tick_facility_progress(now=1012)
    assert len(calls) == 1 and controller.get_controller().queue == []
