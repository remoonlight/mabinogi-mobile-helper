import pytest

from mm_assist.config import ROOT
from mm_assist.life_plan.game_stop import ClientGeometry
from native_geometry import recorded_geometry
from mm_assist.perception import item_sense


def frame(name):
    return recorded_geometry(ROOT / 'tests/fixtures/process_stance' / name)




def test_iron_executor_accepts_native_title_and_rejects_missing_or_wrong_detail(monkeypatch):
    from synthetic_skill_facts import detail as native_detail, resolver
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_detail', 'zh': '技能详情'})
    original = frame('iron_detail_failed_20261010.png')
    missing = frame('iron_detail_failed_20261010.png')
    for image, expected in [(original, 'action_pending'), (missing, 'wrong_gather_detail'), (frame('sheep_detail_20261008.png'), 'wrong_gather_detail')]:
        native = native_detail(image, 'mine', '鐵礦脈') if expected == 'action_pending' else None if image is missing else native_detail(image, 'shear', '雲絮羊')
        native_resolve = resolver([(image, native)])
        clicks = []
        result = execute_skill_nearby(skill_id='mine', item_name='鐵礦脈', output='鐵礦石', grab=lambda: image, do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
        assert result.status == expected
        assert len(clicks) == (1 if expected == 'action_pending' else 0)
        assert native_resolve.reads and all(node == ('gather_detail:' + native['item_name'] if native else 'unknown') for node in native_resolve.reads)


def test_latest_list_to_popup_uses_two_stable_native_observations(monkeypatch):
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.skill_nearby.time.sleep', lambda _: None)
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_skill:herb', 'zh': '生活技能'})
    listing = frame('herb_middle_failed_20261010.png')
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    stable = frame('herb_middle_failed_20261010.png')
    popup = frame('mushroom_detail_20261008.png')
    native = native_list(listing, 'herb', '咻咻蘑菇', point=(1280, 1166))
    native_resolve = resolver([(listing, native), (stable, native), (popup, native_detail(popup, 'herb', '咻咻蘑菇'))])
    captures = iter([listing, stable, popup])
    clicks = []
    result = execute_skill_nearby(skill_id='herb', item_name='咻咻蘑菇', output='咻咻蘑菇', grab=lambda: next(captures), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and len(clicks) == 2
    assert 1116 <= clicks[0][1] <= 1216




@pytest.mark.parametrize('scale', [1, .5])
def test_configured_list_drag_keeps_existing_endpoints_and_short_second_step(scale):
    image = ClientGeometry(tuple(round(value * scale) for value in frame('herb_middle_failed_20261010.png').shape[:2]))
    assert item_sense.item_list_scroll_drag_points(image) == (
        (int(1497.6 * scale), int(1120.32 * scale)), (int(1497.6 * scale), int(672.768 * scale)))
    assert item_sense.item_list_scroll_drag_points(image, step=1) == (
        (int(1497.6 * scale), int(1120.32 * scale)), (int(1497.6 * scale), int(874.1664 * scale)))
