from native_geometry import synthetic_frame

import pytest

from mm_assist.config import AppConfig, ROOT
from mm_assist.nav import map_atlas as maps
from mm_assist.perception.ocr import OcrLine
from mm_assist.platform.window import WindowInfo


@pytest.fixture(autouse=True)
def current_map_parameters(monkeypatch):


    from synthetic_map_stage import native_map_fact
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation',
        lambda _, **kwargs: native_map_fact('cloud'))


def frame():
    return synthetic_frame(ROOT / 'tests/fixtures/process_stance/cloud_region_map_20261007.png')


def header_lines():

    return [OcrLine('歐拉太陸地下雲海曠野', .94785,
                    [[81.5, 34.5], [425., 35.5], [425., 80.5], [81.5, 79.5]])]


def test_native_cloud_page_authorizes_registered_breadcrumb_point(monkeypatch):
    win = WindowInfo(0, 'offline', 0, 0, 1912, 1442)
    clicks = []
    monkeypatch.setattr(maps, '_click', lambda window, x, y, **kwargs: clicks.append((x, y)))
    assert maps._click_ulara_breadcrumb([], win, frame=frame())
    assert clicks == [(116, 59)]


def test_missing_header_has_no_blind_fallback(monkeypatch):
    win = WindowInfo(0, 'offline', 0, 0, 1912, 1442)
    monkeypatch.setattr(maps, '_click', lambda *a, **k: pytest.fail('no visible target'))
    assert not maps._click_ulara_breadcrumb([], win)


def test_real_ascent_uses_new_frame_and_stops_on_unchanged_region(monkeypatch):
    win = WindowInfo(0, 'offline', 0, 0, 1912, 1442)
    image = frame()
    lines = header_lines()
    clicks = []
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **k: (win, image))
    monkeypatch.setattr(maps, '_click', lambda window, x, y, **k: clicks.append((x, y)))
    monkeypatch.setattr(maps, 'snap', lambda *a, **k: (win, image, lines, None))
    monkeypatch.setattr('mm_assist.nav.map_atlas._map_target_view', lambda *a, **k: pytest.fail('region cannot be dragged with continent atlas'))
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    out = maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=image)
    assert clicks == [(116, 59)]
    assert not out['ok'] and out['stage'] == 'continent_region_stuck'


def test_verified_cloud_to_overview_uses_one_ascent_then_allows_atlas(monkeypatch):
    win = WindowInfo(0, 'offline', 0, 0, 1912, 1442)
    initial = frame()
    overview = synthetic_frame(ROOT / 'tests/fixtures/process_stance/continent_bankor_upper.png')
    after = [OcrLine('歐拉大陸', .99, [[80, 35], [230, 35], [230, 65], [80, 65]])]
    clicks = []
    from test_cloud_header_native import current_map
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation',
        lambda _, **kwargs: current_map('continent' if clicks else 'cloud')[0])
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **k: (win, overview if clicks else initial))
    monkeypatch.setattr(maps, '_click', lambda window, x, y, **k: clicks.append((x, y)))
    monkeypatch.setattr(maps, 'snap', lambda *a, **k: (win, overview, after, None))
    monkeypatch.setattr('mm_assist.nav.map_atlas._map_target_view', lambda *a, **kw: None)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    out = maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=header_lines(), img=initial)
    assert clicks == [(116, 59)]
    assert out['stage'] == 'continent_atlas_miss'
