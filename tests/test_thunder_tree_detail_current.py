
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import skill_nearby, ui_act, ui_logic
from native_geometry import recorded_geometry


NAME = '雷擊樹'
CURRENT = 'tests/fixtures/process_stance/thunder_tree_detail_20261203.png'
OLD = 'tests/fixtures/season1_gather_20261125/woodcut_detail.png'
LIST = 'tests/fixtures/season1_gather_20261125/woodcut_list.png'




@pytest.fixture(autouse=True)
def native_detail_only(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('native detail requested a legacy path or real input preparation')
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', forbidden)




@pytest.mark.parametrize('path,entry', [(path,entry) for path in (CURRENT,OLD) for entry in ('list','named_detail') if path==CURRENT or entry=='named_detail'])
def test_thunder_tree_list_or_detail_issues_nearby_once(path, entry, monkeypatch):
    popup = recorded_geometry(ROOT / path)
    if entry == 'list':
        listing = recorded_geometry(ROOT / LIST)
        captures = iter([listing, listing, popup])
        node = 'gather_skill:woodcut'
    else:
        captures = iter([popup, popup])
        node = f'gather_detail:{NAME}'
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    pages=[(popup,native_detail(popup,'woodcut',NAME))]
    if entry=='list':pages.append((listing,native_list(listing,'woodcut',NAME)))
    native_resolve=resolver(pages)
    clicks, issued = [], []
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **kw: {'node': node, 'zh': '生活技能'})
    result = skill_nearby.execute_skill_nearby(skill_id='woodcut', item_name=NAME, output=NAME,
        grab=lambda: next(captures), do_click=lambda *xy: clicks.append(xy) or True,
        on_action_issued=lambda: issued.append(True), defer_completion=True,resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert issued == [True] and len(clicks) == (2 if entry == 'list' else 1)
    assert 680 <= clicks[-1][0] <= 860 and 765 <= clicks[-1][1] <= 815


@pytest.mark.parametrize('missing', ['title', 'prefix', 'suffix', 'missing_native', 'list', 'other_popup'])
def test_thunder_tree_incomplete_or_wrong_page_never_issues_input(missing, monkeypatch):
    image = recorded_geometry(ROOT / CURRENT)
    from synthetic_skill_facts import detail as native_detail, listing as native_list, resolver
    native = native_detail(image, 'woodcut', NAME)
    if missing == 'title':
        native.pop('item_name')
    elif missing == 'prefix':
        native['item_name'] = NAME[1:]
    elif missing == 'suffix':
        native['item_name'] = NAME[:-1]
    elif missing == 'missing_native':
        native = None
    elif missing == 'list':
        native = native_list(image, 'woodcut', NAME)
    else:
        native['item_name'] = '其他目標'
    native_resolve = resolver([(image, native)])
    clicks = []
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **kw: {'node': f'gather_detail:{NAME}'})
    result = skill_nearby.execute_skill_nearby(skill_id='woodcut', item_name=NAME, output=NAME, grab=lambda: image, do_click=lambda *xy: clicks.append(xy) or True, defer_completion=True, resolve=native_resolve)
    assert not result.ok and (not result.action_issued) and (clicks == [])

pytestmark = pytest.mark.no_images
