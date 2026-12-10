from native_geometry import synthetic_frame
import pytest
from mm_assist.config import ROOT
from mm_assist.life_execute.skill_nearby import execute_skill_nearby
from mm_assist.life_execute import ui_logic

def pixels(path):
    frame=synthetic_frame(ROOT/path)
    assert frame is not None
    return frame


@pytest.mark.parametrize('path',[
    'tests/fixtures/life_faults_20261023/iron_detail.png',
    'tests/fixtures/process_stance/iron_detail_failed_20261010.png',
])
def test_current_and_old_popup_title_permit_exactly_one_nearby(monkeypatch,path):
    frame=pixels(path)
    monkeypatch.setattr(ui_logic,'read_inspect_record',lambda **k:{'node':'gather_detail','zh':'技能详情'})
    clicks=[];issued=[]
    from synthetic_skill_facts import detail as native_detail, resolver
    native_resolve=resolver([(frame,native_detail(frame,'mine','鐵礦脈'))])
    result=execute_skill_nearby(skill_id='mine',item_name='鐵礦脈',output='鐵礦石',
        grab=lambda:frame,do_click=lambda *p:clicks.append(p) or True,
        on_action_issued=lambda:issued.append(True),defer_completion=True,resolve=native_resolve)
    assert result.action_issued and result.status=='action_pending'
    assert len(clicks)==1 and issued==[True]

@pytest.mark.parametrize('kind', ['wrong_title', 'missing_title', 'missing_nearby', 'missing_native'])
def test_other_or_incomplete_popup_never_uses_plausible_display_name(monkeypatch, kind):
    frame = pixels('tests/fixtures/life_faults_20261023/iron_detail.png')
    from synthetic_skill_facts import detail as native_detail, resolver
    native = native_detail(frame, 'mine', '鐵礦脈')
    if kind=='missing_title':native.pop('item_name')
    elif kind=='missing_nearby':native['buttons'].pop('尋找附近位置')
    elif kind=='missing_native':native=None
    else:native['item_name']='其他目標'
    native_resolve = resolver([(frame, native)])
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **k: {'node': 'gather_detail:鐵礦脈', 'zh': '技能详情-鐵礦脈'})
    monkeypatch.setattr(ui_logic,'skip_wait_ui_params',lambda:True)
    result = execute_skill_nearby(skill_id='mine', item_name='鐵礦脈', output='鐵礦石', grab=lambda: frame, do_click=lambda *p: pytest.fail('no input on unproved popup'), defer_completion=True, resolve=native_resolve)
    assert not result.ok and not result.action_issued
    assert result.status==('寻找附近位置' if kind=='missing_nearby' else 'wrong_gather_detail')

def test_actual_list_to_popup_chain_requires_both_registered_names(monkeypatch):
    listing = pixels('tests/fixtures/life_faults_20261023/mine_list.png')
    popup = pixels('tests/fixtures/life_faults_20261023/iron_detail.png')
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    stable = listing.copy()
    native = native_list(listing, 'mine', '鐵礦脈')
    native_resolve = resolver([(listing, native), (stable, native), (popup, native_detail(popup, 'mine', '鐵礦脈'))])
    frames = iter([listing, stable, popup])
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **k: {'node': 'gather_skill:mine', 'zh': '生活技能'})
    clicks = []
    result = execute_skill_nearby(skill_id='mine', item_name='鐵礦脈', output='鐵礦石', grab=lambda: next(frames), do_click=lambda *p: clicks.append(p) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued and (len(clicks) == 2)
