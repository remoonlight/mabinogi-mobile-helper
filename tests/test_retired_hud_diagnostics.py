import pytest
from mm_assist.life_plan.game_stop import ClientGeometry

from mm_assist.perception import hud_entry_locator as locator


@pytest.mark.parametrize('kind',['avatar','combat','stop','custom','craft'])
def test_retired_diagnostic_locator_returns_no_image_or_roi_point(monkeypatch,tmp_path,kind):
    asset=tmp_path/'legacy.png';asset.write_bytes(b'not a raster')
    entry={'id':kind,'locator':{'detector':'template','template':str(asset),'roi':[.1,.1,.2,.2],
                              'maturity':'accepted','match':'fuzzy'}}
    def forbidden(*a,**k):pytest.fail('retired HUD diagnostic used image matching')
    monkeypatch.setattr('mm_assist.platform.match.match_template',forbidden)
    monkeypatch.setattr('cv2.imread',forbidden)
    monkeypatch.setattr('cv2.imdecode',forbidden)
    result=locator.locate_hud_entry(entry,ClientGeometry((1440,1920)),prefer_roi_center=True)
    assert result['status']=='retired' and result['entry_id']==kind
    assert result['click'] is None and result['feature_rect_client'] is None
    assert not any(result[k] for k in ('feature_ok','position_ok','provisional','accepted'))


@pytest.mark.parametrize('kind',['stop','custom'])
def test_retired_locator_does_not_read_live_memory_without_frame(monkeypatch,kind):
    def forbidden(*a,**k):pytest.fail('retired diagnostic read live memory')
    monkeypatch.setattr('mm_assist.memory.readers.ui_stack.shared_ui_stack_reader',forbidden)
    result=locator.locate_hud_entry({'id':kind},None)
    assert result['status']=='retired' and result['click'] is None


@pytest.mark.parametrize('kind',['craft','custom'])
def test_retired_navigation_entry_never_enters_npc_image_or_ocr_detection(monkeypatch,kind):
    from mm_assist.life_execute import ui_nav,repair_dialog
    monkeypatch.setattr(repair_dialog,'npc_dialog_visible',lambda *a:pytest.fail('retired entry requested NPC recognition'))
    assert ui_nav._hud_xy(ClientGeometry((1440,1920)),kind,root=None) is None
