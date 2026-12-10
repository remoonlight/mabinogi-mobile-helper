
import pytest

from mm_assist.config import ROOT
from native_geometry import recorded_geometry
from mm_assist.life_plan.game_stop import ClientGeometry

CASES = [('sheep_detail_20261008.png', '捲毛羊', 'shear', '高級羊毛'),
         ('mushroom_detail_20261008.png', '咻咻蘑菇', 'herb', '咻咻蘑菇')]




def frame(filename):
    return recorded_geometry(ROOT/'tests/fixtures/process_stance'/filename)


@pytest.mark.parametrize('coarse_display', [False, True])
@pytest.mark.parametrize('filename,name,sid,output', CASES)
def test_real_popup_title_and_executor_without_ocr(monkeypatch, filename, name, sid, output, coarse_display):
    original = frame(filename)
    from synthetic_skill_facts import detail as native_detail, resolver
    native_resolve = resolver([(original, native_detail(original, sid, name))])
    title_reads = []

    def read_title(*args, **kwargs):
        title_reads.append(args[0])
        pytest.fail('native detail requested image/OCR title identity')
    monkeypatch.setattr('mm_assist.platform.match.match_template', read_title)
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': 'gather_detail' if coarse_display else f'gather_detail:{name}', 'zh': '技能详情' if coarse_display else f'技能详情-{name}'})
    clicks, issued = ([], [])
    result = execute_skill_nearby(skill_id=sid, item_name=name, output=output, grab=lambda: original, do_click=lambda x, y: clicks.append((x, y)) or True, on_action_issued=lambda: issued.append(True), defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert len(clicks) == 1 and issued == [True]
    assert 680 <= clicks[0][0] <= 860 and 765 <= clicks[0][1] <= 815
    assert len(title_reads) == 0, 'native detail must not request image title identity'
    assert len(native_resolve.reads) == 1


@pytest.mark.parametrize('next_page', ['correct', 'wrong', 'unknown_target', 'exception'])
def test_nearby_wait_rechecks_title_after_every_capture_even_with_reused_buffer(monkeypatch, next_page):
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    from mm_assist.perception import item_sense
    from mm_assist.life_execute import ui_logic
    from synthetic_skill_facts import detail as native_detail, resolver
    original = frame(CASES[0][0])
    captures, clicks, nearby_calls = ([], [], [])

    def grab():
        captures.append(True)
        if len(captures) > 1 and next_page == 'exception':
            raise RuntimeError('offline recapture failed')
        return original

    def native_resolve(image):
        target = '捲毛羊'
        if len(captures) > 1 and next_page == 'wrong':
            target = '烏雲羊'
        elif len(captures) > 1 and next_page == 'unknown_target':
            target = '尚未登錄的羊'
        return resolver([(image, native_detail(image, 'shear', target))])(image)

    def nearby(*a, **k):
        nearby_calls.append(True)
        return {'ok': len(nearby_calls) > 1, 'click_client': [760, 790]}
    monkeypatch.setattr(ui_logic, 'read_inspect_record', lambda **k: {'node': 'gather_detail:捲毛羊', 'zh': '技能详情'})
    monkeypatch.setattr(ui_logic, 'skip_wait_ui_params', lambda: False)
    monkeypatch.setattr(item_sense, 'locate_find_nearby', nearby)
    result = execute_skill_nearby(skill_id='shear', item_name='捲毛羊', output='高級羊毛', grab=grab, do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert len(captures) == 2
    assert len(clicks) == (1 if next_page == 'correct' else 0)
    assert result.status == ('action_pending' if next_page == 'correct' else 'error' if next_page == 'exception' else 'wrong_gather_detail')




@pytest.mark.parametrize('filename,name,sid,output', CASES)
def test_wrong_actual_popup_never_dispatches(monkeypatch, filename, name, sid, output):
    from synthetic_skill_facts import detail as native_detail, resolver
    def forbidden(*a,**kw):pytest.fail('native wrong detail used OCR/images')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    wrong_file,wrong_name,wrong_sid,_=CASES[1 if sid=='shear' else 0]
    other=frame(wrong_file)
    native_resolve=resolver([(other,native_detail(other,wrong_sid,wrong_name))])
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record',
                        lambda **kw: {'node': f'gather_detail:{name}', 'zh': f'技能详情-{name}'})
    clicks = []
    result = execute_skill_nearby(skill_id=sid, item_name=name, output=output,
        grab=lambda: other, do_click=lambda x, y: clicks.append((x, y)) or True,
        defer_completion=True,resolve=native_resolve)
    assert result.status == 'wrong_gather_detail' and not result.action_issued and not clicks
    assert native_resolve.reads==['gather_detail:'+wrong_name]






@pytest.mark.parametrize('filename,name,sid,output', CASES)
def test_list_to_popup_chain_uses_native_facts(monkeypatch, filename, name, sid, output):
    from mm_assist.perception import item_sense
    from mm_assist.life_execute.skill_nearby import execute_skill_nearby

    def forbidden(*a, **kw):
        pytest.fail('native list or nearby used image/OCR')
    monkeypatch.setattr('mm_assist.platform.match.match_template', forbidden)
    list_name = 'shear_list_updated_20261005.png' if sid == 'shear' else 'herb_list_updated_20261006.png'
    listing, popup = (frame(list_name), frame(filename))
    from synthetic_skill_facts import listing as native_list, detail as native_detail, resolver
    native = native_list(listing, sid, name, point=(1280, 760))
    card = native_detail(popup, sid, name)
    native_resolve = resolver([(listing, native), (popup, card)])
    hit = item_sense.locate_skill_item(listing, skill_id=sid, name=name, memory_view=native)
    assert hit['ok'] and hit['src'] == 'memory'
    captures = iter([listing, listing, popup])
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.read_inspect_record', lambda **kw: {'node': f'gather_skill:{sid}', 'zh': '生活技能'})
    clicks = []
    result = execute_skill_nearby(skill_id=sid, item_name=name, output=output, grab=lambda: next(captures), do_click=lambda x, y: clicks.append((x, y)) or True, defer_completion=True, resolve=native_resolve)
    assert result.status == 'action_pending' and result.action_issued
    assert len(clicks) == 2 and clicks[0] == tuple(hit['click_client'])
    absent = listing
    assert not item_sense.locate_skill_item(absent, skill_id=sid, name=name, memory_view={**native, 'buttons': {}})['ok']
    assert not item_sense.locate_find_nearby(ClientGeometry(popup.shape), allow_ocr=False, memory_view={**card, 'buttons': {}})['ok']
