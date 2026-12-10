import pytest
from native_geometry import recorded_geometry
from mm_assist.life_plan.game_stop import ClientGeometry

from mm_assist.config import ROOT
from mm_assist.perception import item_sense
from mm_assist.life_execute.skill_nearby import execute_skill_nearby


def frame(name):
    return recorded_geometry(ROOT / 'tests/fixtures/process_stance' / name)


@pytest.fixture(autouse=True)
def no_delay(monkeypatch):
    monkeypatch.setattr('mm_assist.life_execute.skill_nearby.time.sleep', lambda _: None)


def test_current_visible_sheep_row_reaches_verified_popup_and_nearby(monkeypatch):
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    listing = frame('shear_list_failed_20261008.png')
    popup = frame('sheep_detail_20261008.png')
    native = native_list(listing, 'shear', '捲毛羊', point=(1280, 1080))
    native_resolve = resolver([(listing, native), (popup, native_detail(popup, 'shear', '捲毛羊'))])
    hit = item_sense.locate_skill_item(listing, skill_id='shear', name='捲毛羊', memory_view=native)
    assert hit['ok']
    assert 1080 <= hit['click_client'][0] <= 1330
    assert 1030 <= hit['click_client'][1] <= 1140
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_skill:shear', 'zh': '生活技能'})
    captures = iter([listing, listing, popup])
    clicks = []
    result = execute_skill_nearby(skill_id='shear', item_name='捲毛羊', output='高級羊毛', grab=lambda: next(captures), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert len(clicks) == 2 and clicks[0] == tuple(hit['click_client'])
    hidden = {**native, 'buttons': {}}
    assert not item_sense.locate_skill_item(listing, skill_id='shear', name='捲毛羊', memory_view=hidden)['ok']


def test_current_mushroom_below_viewport_has_image_scroll_evidence(monkeypatch):
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    listing = frame('herb_list_failed_20261008.png')
    native = native_list(listing, 'herb', '咻咻蘑菇', visible=False)
    miss = item_sense.locate_skill_item(listing, skill_id='herb', name='咻咻蘑菇', memory_view=native)
    assert not miss['ok'] and 'click_client' not in miss
    assert miss['scroll_plan']['direction'] == 'down'
    assert '藥草' in miss['scroll_plan']['visible_names']
    visible = frame('herb_list_updated_20261006.png')
    popup = frame('mushroom_detail_20261008.png')
    native_resolve = resolver([(listing, native), (visible, native_list(visible, 'herb', '咻咻蘑菇')), (popup, native_detail(popup, 'herb', '咻咻蘑菇'))])
    captures = iter([listing, visible, visible, popup])
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_skill:herb', 'zh': '生活技能'})
    clicks = []
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇', grab=lambda: next(captures), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert len(clicks) == 2
    assert 735 <= clicks[0][1] <= 790


def test_image_only_miss_without_full_row_anchor_does_not_scroll_or_click(monkeypatch):
    from synthetic_skill_facts import listing as native_list, resolver
    listing = frame('herb_list_failed_20261008.png')
    native = {**native_list(listing, 'herb', '咻咻蘑菇', visible=False), 'buttons': {}}
    miss = item_sense.locate_skill_item(listing, skill_id='herb', name='咻咻蘑菇', memory_view=native)
    assert not miss['ok'] and 'click_client' not in miss
    assert (miss.get('scroll_plan') or {}).get('direction') != 'down'
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_skill:herb', 'zh': '生活技能'})
    clicks = []
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇', grab=lambda: listing, do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=resolver([(listing, native)]))
    assert result.status == 'item_not_visible' and (not result.action_issued)
    assert clicks == []


def test_next_viewport_without_image_evidence_stops_before_second_drag(monkeypatch):
    from synthetic_skill_facts import listing as native_list, resolver
    listing = frame('herb_list_failed_20261008.png')
    empty = ClientGeometry(listing.shape[:2])
    native = native_list(listing, 'herb', '咻咻蘑菇', visible=False)
    native_resolve = resolver([(listing, native), (empty, {**native, 'buttons': {}})])
    captures = iter([listing, empty])
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_skill:herb', 'zh': '生活技能'})
    clicks, progress = ([], [])
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇', grab=lambda: next(captures), do_click=lambda x, y: clicks.append((x, y)) or True, on_progress=progress.append, defer_completion=True, resolve=native_resolve)
    assert result.status == 'item_not_visible' and (not result.action_issued)
    assert progress.count('下翻详情物') == 1
    assert clicks == []
