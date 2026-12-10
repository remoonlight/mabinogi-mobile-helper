
import pytest

from mm_assist.config import ROOT
from mm_assist.life_execute import skill_nearby, ui_act, ui_logic
from native_geometry import recorded_geometry


CURRENT = 'tests/fixtures/process_stance/soft_mushroom_detail_20261201.png'
OLD = 'tests/fixtures/season1_gather_20261125/herb_detail.png'






@pytest.fixture(autouse=True)
def native_detail_only(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('native detail requested a legacy path or real input preparation')
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', forbidden)
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)


@pytest.mark.parametrize('path', [CURRENT, OLD])
def test_actual_soft_mushroom_detail_issues_nearby_once(path, monkeypatch):
    image = recorded_geometry(ROOT / path)
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    monkeypatch.setattr(ui_act, 'prepare_to', lambda *a, **kw: pytest.fail('already at detail'))
    clicks, issued = [], []
    from synthetic_skill_facts import detail as native_detail, resolver
    native_resolve=resolver([(image,native_detail(image,'herb','柔柔蘑菇'))])
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **kw: {'node': 'gather_detail:柔柔蘑菇', 'zh': '技能详情'})
    result = skill_nearby.execute_skill_nearby(skill_id='herb', item_name='柔柔蘑菇', output='柔柔蘑菇',
        grab=lambda: image, do_click=lambda *xy: clicks.append(xy) or True,
        on_action_issued=lambda: issued.append(True), defer_completion=True,resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert issued == [True] and len(clicks) == 1
    assert 680 <= clicks[0][0] <= 860 and 765 <= clicks[0][1] <= 815


@pytest.mark.parametrize('missing', ['title', 'missing_native', 'other_mushroom', 'list'])
def test_soft_mushroom_incomplete_or_wrong_page_never_issues_input(missing, monkeypatch):
    image = recorded_geometry(ROOT / CURRENT)
    from synthetic_skill_facts import detail as native_detail, listing as native_list, resolver
    native = native_detail(image, 'herb', '柔柔蘑菇')
    if missing == 'title':
        native.pop('item_name')
    elif missing == 'missing_native':
        native = None
    elif missing == 'list':
        native = native_list(image, 'herb', '柔柔蘑菇')
    else:
        native['item_name'] = '其他目標'
    native_resolve = resolver([(image, native)])
    monkeypatch.setattr(ui_act, 'pump_aborted', lambda: False)
    clicks = []
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **kw: {'node': 'gather_detail', 'zh': '技能详情'})
    result = skill_nearby.execute_skill_nearby(skill_id='herb', item_name='柔柔蘑菇', output='柔柔蘑菇', grab=lambda: image, do_click=lambda *xy: clicks.append(xy) or True, defer_completion=True, resolve=native_resolve)
    assert not result.ok and (not result.action_issued)
    assert clicks == []
