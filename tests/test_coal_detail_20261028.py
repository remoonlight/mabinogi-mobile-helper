from native_geometry import synthetic_frame

import pytest

from mm_assist.config import ROOT


def load(path):
    return synthetic_frame(ROOT / path)


CURRENT = 'tests/fixtures/process_stance/coal_detail_20261028.png'
OLD = 'tests/fixtures/life_faults_20261024/coal_detail.png'


@pytest.mark.parametrize('path,display_node', [(path,node) for path in (CURRENT,OLD) for node in ('gather_detail','gather_detail:煤炭礦脈','gather_skill:mine') if path==CURRENT or node=='gather_detail:煤炭礦脈'])
def test_coal_actual_popup_reaches_nearby_without_ocr(monkeypatch, path, display_node):
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby


    image = load(path)
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record',
                        lambda **k: {'node': display_node, 'zh': '技能详情'})
    clicks, issued = [], []
    from synthetic_skill_facts import detail as native_detail, resolver
    native_resolve=resolver([(image,native_detail(image,'mine','煤炭礦脈'))])
    result = execute_skill_nearby(skill_id='mine', item_name='煤炭礦脈', output='煤炭',
        grab=lambda: image, do_click=lambda x, y: clicks.append((x, y)) or True,
        on_action_issued=lambda: issued.append(True), defer_completion=True,resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert issued == [True] and len(clicks) == 1
    assert 679 <= clicks[0][0] <= 830 and 783 <= clicks[0][1] <= 820




@pytest.mark.parametrize('wrong', ['title_missing', 'nearby_missing', 'native_missing', 'iron'])
def test_wrong_or_incomplete_coal_popup_never_clicks(monkeypatch, wrong):
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    image = load(CURRENT)
    from synthetic_skill_facts import detail as native_detail, resolver
    native = native_detail(image, 'mine', '煤炭礦脈')
    if wrong == 'title_missing':
        native.pop('item_name')
    elif wrong == 'nearby_missing':
        native['buttons'].pop('尋找附近位置')
    elif wrong == 'native_missing':
        native = None
    else:
        native['item_name'] = '其他目標'
    native_resolve = resolver([(image, native)])
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **k: {'node': 'gather_detail:煤炭礦脈', 'zh': '技能详情'})
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.skip_wait_ui_params',lambda:True)
    clicks = []
    result = execute_skill_nearby(skill_id='mine', item_name='煤炭礦脈', output='煤炭', grab=lambda: image, do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert not clicks and not result.action_issued
    assert result.status==('寻找附近位置' if wrong=='nearby_missing' else 'wrong_gather_detail')
