from synthetic_map_stage import declare_map_stage
from native_geometry import recorded_geometry
import time
import pytest

from mm_assist.config import ROOT, AppConfig
from mm_assist.nav import map_atlas as maps
from mm_assist.perception.ocr import OcrLine
from mm_assist.platform.window import WindowInfo


def frame(name='continent_city_chip.png'):
    return recorded_geometry(ROOT / 'tests/fixtures/process_stance' / name)


def test_laerte_split_title_failure_requires_ascent_before_atlas(monkeypatch):
    declare_map_stage(monkeypatch, 'laert')
    img = frame('laerte_region_split_title.png')
    win = WindowInfo(0, 'offline', 0, 0, img.shape[1], img.shape[0])
    lines = [OcrLine(text=text, confidence=1, box=[[x, 35], [x+width, 35],
            [x+width, 65], [x, 65]]) for text,x,width in
            [('歐拉大陸', 80, 140), ('萊爾特丘陵', 270, 190)]]
    calls = []
    def ascent(*args):
        calls.append('ascent')
        return win, lines, 'region'
    monkeypatch.setattr(maps, 'click_ulara_and_read_map', ascent)
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **k: (win, img))
    monkeypatch.setattr(maps, '_map_target_view', lambda *a, **k: pytest.fail('region cannot use atlas drag'))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    result = maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=img)
    assert calls == ['ascent']
    assert not result['ok'] and result['stage'] == 'continent_region_stuck'


def test_verified_canvas_skips_false_breadcrumb_ascent(monkeypatch):
    declare_map_stage(monkeypatch, 'continent')
    img = frame()
    win = WindowInfo(0, 'fixture', 0, 0, img.shape[1], img.shape[0])
    lines = [OcrLine(text='歐拉大陸／庫漢', confidence=1,
                     box=[[80, 40], [370, 40], [370, 65], [80, 65]])]
    monkeypatch.setattr(maps, 'click_ulara_and_read_map',
                        lambda *a, **k: pytest.fail('proven canvas needs no ascent'))
    monkeypatch.setattr(maps, '_map_target_view',
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('atlas reached after independent proof')))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    with pytest.raises(RuntimeError, match='atlas reached after independent proof'):
        maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=img)


def test_updated_north_canvas_does_not_click_unchanged_breadcrumb(monkeypatch):
    declare_map_stage(monkeypatch, 'continent')
    img = frame('continent_laerte_update.png')
    win = WindowInfo(0, 'fixture', 0, 0, img.shape[1], img.shape[0])
    lines = [OcrLine(text='歐拉大陸／萊爾特丘陵', confidence=1,
                     box=[[80, 40], [480, 40], [480, 65], [80, 65]])]
    monkeypatch.setattr(maps, 'click_ulara_and_read_map',
                        lambda *a, **k: pytest.fail('independent north canvas needs no ascent'))
    monkeypatch.setattr(maps, '_map_target_view',
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('north atlas reached')))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    with pytest.raises(RuntimeError, match='north atlas reached'):
        maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=img)


def test_bankor_failure_reaches_city_navigation_without_breadcrumb_click(monkeypatch):
    declare_map_stage(monkeypatch, 'continent')
    img = frame('continent_bankor_failure.png')
    win = WindowInfo(0, 'fixture', 0, 0, img.shape[1], img.shape[0])
    lines = [OcrLine(text='歐拉大陸／班克爾', confidence=1,
                     box=[[80, 40], [480, 40], [480, 65], [80, 65]])]
    monkeypatch.setattr(maps, 'click_ulara_and_read_map',
                        lambda *a, **k: pytest.fail('proven Bankor canvas needs no ascent'))
    monkeypatch.setattr(maps, '_map_target_view',
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('Bankor atlas reached')))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    with pytest.raises(RuntimeError, match='Bankor atlas reached'):
        maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=img)


def test_bankor_town_failure_is_not_continent_and_ascends_once(monkeypatch):
    declare_map_stage(monkeypatch, lambda: 'continent' if calls else 'laert')
    import json
    town = frame('bankor_town_map.png')
    overview = frame('continent_bankor_upper.png')
    row = json.loads((ROOT/'tests/fixtures/process_stance/bankor_town_map.json').read_text(encoding='utf-8'))
    lines = [OcrLine(**line) for line in row['lines']]
    win = WindowInfo(0, 'fixture', 0, 0, town.shape[1], town.shape[0])
    calls = []
    def ascend(*args, **kwargs):
        calls.append(1)
        assert len(calls) == 1, 'fresh overview needs no second breadcrumb input'
        return win, lines, 'region'
    ascend.last_changed = True
    monkeypatch.setattr(maps, 'click_ulara_and_read_map', ascend)
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **k: (win, overview))
    def drag(*args, **kwargs):
        assert calls == [1], 'town must ascend before continent navigation'
        raise RuntimeError('Bankor town correctly ascended')
    monkeypatch.setattr(maps, '_map_target_view', drag)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    with pytest.raises(RuntimeError, match='correctly ascended'):
        maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=town)


def test_bankor_town_current_listener_is_map_in_display_and_direct_navigation(monkeypatch):
    from types import SimpleNamespace
    from mm_assist.life_plan.node_inspect import compute_inspect
    from mm_assist.life_execute.ui_logic import resolve_navigation
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    town = frame('bankor_town_map.png')
    view = SimpleNamespace(ui_stack_names=['MapUIInstance'], ui_stack_ready=True,
        ui_stack_ts=time.time(), map_identity=(0x50000,0x60000,0x70000),
        fixture_adapter='synthetic_current_listener_for_bankor_frame')
    assert compute_inspect(town, view=view)['node'] == 'map'
    class Reader:
        def read(self, **kwargs):
            return UiStackSnap(names=['MapUIInstance'], ready=True,
                map_identity=(0x50000,0x60000,0x70000), sampled_ts=time.time())
    assert resolve_navigation(town, reader=Reader()).node == 'map'
    view.ui_stack_ready = False
    assert compute_inspect(town, view=view)['node'] == ''


def test_resume_from_bankor_town_closes_verified_map_before_hud(monkeypatch):
    from mm_assist.life_execute import ui_logic, ui_nav
    from mm_assist.memory.readers.ui_stack import UiStackSnap
    from mm_assist.safety.autofarm_gates import reset_stage_gates_for_tests
    town = frame('bankor_town_map.png')
    import json
    native = json.loads((ROOT/'tests/fixtures/prefab_controls/map_close_current_20261208.json').read_text('utf8'))['fact']
    class Reader:
        _h = 1
        def read_map_ui(self, *args):return native
        def read(self, **kwargs):
            return UiStackSnap(names=['MapUIInstance'], ready=True,
                map_identity=tuple(native['map_identity']), process_identity=native['process_identity'], sampled_ts=time.time())
    state = {'closed': False}
    def resolve(img):
        if state['closed']:
            return ui_logic.UiWhere('main_hud', 0, 0, 0, 'fixture', stack_ready=True)
        return ui_logic.resolve_navigation(img, reader=Reader())
    clicks = []
    def click(x, y):
        clicks.append((x, y))
        assert x > 1800 and y < 100, 'must recognize map X, never click HUD menu on map'
        state['closed'] = True
        return True
    monkeypatch.setattr(ui_nav, 'resolve_navigation', resolve)
    reset_stage_gates_for_tests()
    try:
        result = ui_nav.ensure_node('main_hud', grab=lambda: town, click=click, sleep_fn=lambda _: None)
        assert result.ok, result
        assert len(clicks) == 1
    finally:
        reset_stage_gates_for_tests()


def test_map_location_panel_instance_cannot_be_promoted_to_hud():
    from mm_assist.memory.readers.ui_stack import stack_node, left_main_hud
    names = ['MapLocationPanelUIInstance']
    assert stack_node(names,ready=True) == 'map'
    assert left_main_hud(names)


@pytest.mark.parametrize('vanished', [False,True])
def test_town_nerys_click_uses_fresh_portrait_and_never_player_projection(monkeypatch,vanished):
    import json
    native=json.loads((ROOT/'tests/fixtures/prefab_controls/map_marker_current_20261208.json').read_text('utf8'))['fact']
    win=WindowInfo(0,'native fixture',0,0,*native['screen_size'])
    observations=iter([native,None if vanished else native])
    monkeypatch.setattr(maps,'_map_target_view',lambda *a,**kw:next(observations,None if vanished else native))
    monkeypatch.setattr(maps,'refresh_window',lambda window:window)
    monkeypatch.setattr('mm_assist.perception.game_frame.ensure_game_frame',lambda *a,**k:pytest.fail('native target needs no screenshot'))
    monkeypatch.setattr(maps,'_grab_map_frame',lambda *a,**k:pytest.fail('native target needs no frame'))
    monkeypatch.setattr(maps,'_npc_card_view',lambda *a: {'npc_name':'奈麗絲','fixture_adapter':'declared_native_card_after_portrait_click'})
    monkeypatch.setattr(maps,'_drag_map',lambda *a,**k:pytest.fail('no blind drag'))
    clicks = []
    monkeypatch.setattr(maps,'_click_norm',lambda w,x,y:clicks.append((x*w.width,y*w.height)))
    result = maps.town_pixel_click_npc(AppConfig(),win)
    if vanished:
        assert result['stage'] == 'npc_avatar_unverified' and not result['ok']
        assert not clicks
    else:
        assert result['ok'],result
        assert len(clicks) == 1
        assert clicks[0] == pytest.approx((1084,591),abs=3)
