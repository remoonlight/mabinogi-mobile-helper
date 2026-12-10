
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute.skill_nearby import execute_skill_nearby
from native_geometry import recorded_geometry
from mm_assist.perception import item_sense


FIXTURES = ROOT / 'tests/fixtures/season1_gather_20261125'
CASES = [
    ('daily', '蜘蛛絲團'), ('woodcut', '雷擊樹'), ('mine', '隕鐵礦脈'),
    ('herb', '柔柔蘑菇'), ('shear', '雲絮羊'), ('harvest', '稻米'),
    ('hoe', '南瓜'), ('insect', '荒涼的昆蟲群'),
]




@pytest.mark.parametrize(('sid', 'name'), CASES)
def test_s1_target_uses_native_rows_title_and_nearby(monkeypatch, sid, name):

    def forbidden(*args, **kwargs):
        pytest.fail('native S1 target used a template matcher')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    listing, popup = (recorded_geometry(FIXTURES / f'{sid}_list.png'), recorded_geometry(FIXTURES / f'{sid}_detail.png'))
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    native = native_list(listing, sid, name, point=(1280, 1326))
    card = native_detail(popup, sid, name)
    native_resolve = resolver([(listing, native), (popup, card)])
    hit = item_sense.locate_skill_item(listing, skill_id=sid, name=name, memory_view=native)
    assert hit['ok'] and 1307 <= hit['click_client'][1] < 1345
    nearby = item_sense.locate_find_nearby(popup, allow_ocr=False, memory_view=card)
    assert nearby['ok']
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': f'gather_skill:{sid}', 'zh': '生活技能'})
    captures = iter([listing, listing, popup])
    clicks = []
    result = execute_skill_nearby(skill_id=sid, item_name=name, output=name, grab=lambda: next(captures), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert clicks == [tuple(hit['click_client']), tuple(nearby['click_client'])]
    hidden_name = listing
    assert not item_sense.locate_skill_item(hidden_name, skill_id=sid, name=name, memory_view={**native, 'buttons': {}})['ok']
    assert not item_sense.locate_skill_item(popup, skill_id=sid, name=name, memory_view=card)['ok']
    other_sid = 'insect' if sid != 'insect' else 'woodcut'
    assert not item_sense.locate_skill_item(recorded_geometry(FIXTURES / f'{other_sid}_list.png'), skill_id=sid, name=name, memory_view=native_list(recorded_geometry(FIXTURES / f'{other_sid}_list.png'), other_sid, name))['ok']
