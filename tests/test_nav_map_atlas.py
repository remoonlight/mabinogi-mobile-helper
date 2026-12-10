
from __future__ import annotations
from synthetic_map_stage import declare_map_stage, native_map_fact

import pytest
from mm_assist.life_plan.game_stop import ClientGeometry

from mm_assist.config import AppConfig
from mm_assist.perception.ocr import OcrLine
from mm_assist.platform.window import WindowInfo


def _line(text: str, x: int, y: int, w: int = 80, h: int = 24) -> OcrLine:
    return OcrLine(
        text,
        0.9,
        [[x, y], [x + w, y], [x + w, y + h], [x, y + h]],
    )




@pytest.mark.parametrize("changed", [True, False])
def test_continent_entry_stops_when_breadcrumb_does_not_ascend(monkeypatch, changed):
    declare_map_stage(monkeypatch, 'laert')
    import mm_assist.nav.map_atlas as maps

    win = WindowInfo(0, "t", 0, 0, 1912, 1442)
    img = ClientGeometry((1442, 1912))
    lines = [_line("歐拉大陸／狼之森林", 80, 40, w=290)]
    clicks = []

    def breadcrumb(cfg, window, current):
        clicks.append(current)
        return window, lines, "region"

    breadcrumb.last_changed = changed
    monkeypatch.setattr(maps, "click_ulara_and_read_map", breadcrumb)
    monkeypatch.setattr(maps, "snap", lambda *a, **k: (win, img, lines, None))
    monkeypatch.setattr(maps, "_grab_map_frame", lambda *a, **k: (win, img))
    monkeypatch.setattr(maps, "open_map", lambda *a, **k: pytest.fail("must not reopen"))
    monkeypatch.setattr(maps, "ensure_map_closed", lambda *a, **k: pytest.fail("must not close/reopen"))
    monkeypatch.setattr(maps,'_map_target_view',lambda *a,**k:pytest.fail('detail cannot read continent target'))
    monkeypatch.setattr("mm_assist.safety.input.release_mouse_buttons", lambda: None)

    out = maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=lines, img=img)
    assert len(clicks) == 1
    assert out["ok"] is False
    assert out["stage"] == "continent_region_stuck"


def test_city_detail_ascends_before_loading_continent_atlas(monkeypatch):
    import mm_assist.nav.map_atlas as maps

    win = WindowInfo(0, "t", 0, 0, 1912, 1442)
    img = ClientGeometry((1442, 1912))
    detail = [_line("歐拉大陸／庫漢", 80, 40, w=290), _line("地下城", 600, 600)]
    overview = [_line("歐拉大陸", 80, 40), _line("杜巴頓", 600, 600)]
    clicks = []
    from test_cloud_header_native import current_map
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation',
        lambda _, **kwargs: current_map('continent' if clicks else 'laert')[0])
    monkeypatch.setattr(maps, "_grab_map_frame", lambda *a, **k: (win, img))
    monkeypatch.setattr(maps, "_click", lambda window, x, y, **k: clicks.append((x, y)))
    monkeypatch.setattr(maps, "snap", lambda *a, **k: (win, img, overview, None))

    def atlas(*args, **kwargs):
        assert len(clicks) == 1
        return None

    monkeypatch.setattr("mm_assist.nav.map_atlas._map_target_view", atlas)
    monkeypatch.setattr("mm_assist.safety.input.release_mouse_buttons", lambda: None)
    out = maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=detail, img=img)
    assert clicks == [(116, 59)]
    assert out["stage"] == "continent_atlas_miss"


def test_verified_town_to_region_can_ascend_next_layer(monkeypatch):
    declare_map_stage(monkeypatch, lambda: 'continent' if len(clicks)>1 else 'laert' if clicks else 'declared_town')
    import mm_assist.nav.map_atlas as maps

    win = WindowInfo(0, "t", 0, 0, 1912, 1442)
    img = ClientGeometry((1442, 1912))
    town = [_line("城鎮地圖", 80, 40), _line("旅館", 600, 600)]
    region = [_line("歐拉大陸／狼之森林", 80, 40, w=290)]
    overview = [_line("歐拉大陸", 80, 40), _line("杜巴頓", 600, 600)]
    pages = iter([(region, "region"), (overview, "continent")])
    clicks = []
    from test_cloud_header_native import current_map
    monkeypatch.setattr('mm_assist.life_execute.ui_logic.resolve_navigation',
        lambda _, **kwargs: current_map('continent' if len(clicks)>1 else 'laert')[0])

    def breadcrumb(cfg, window, current):
        clicks.append(current)
        after, level = next(pages)
        return window, after, level

    breadcrumb.last_changed = True
    monkeypatch.setattr(maps, "click_ulara_and_read_map", breadcrumb)
    monkeypatch.setattr(maps, "_grab_map_frame", lambda *a, **k: (win, img))
    monkeypatch.setattr("mm_assist.nav.map_atlas._map_target_view", lambda *a, **kw: None)
    monkeypatch.setattr("mm_assist.safety.input.release_mouse_buttons", lambda: None)
    out = maps.continent_pixel_enter_dubarton(AppConfig(), win, lines=town, img=img)
    assert len(clicks) == 2
    assert out["stage"] == "continent_atlas_miss"


def test_town_pixel_click_npc_dry_run_no_nameerror(monkeypatch):
    from mm_assist.nav import map_atlas as maps
    cfg=AppConfig();win=WindowInfo(0,'offline',0,0,1920,1440)
    monkeypatch.setattr(maps,'refresh_window',lambda window:window)
    monkeypatch.setattr(maps,'_map_target_view',lambda *a,**kw:None)
    monkeypatch.setattr(maps,'_drag_map',lambda *a,**kw:pytest.fail('unready map dragged'))
    monkeypatch.setattr(maps,'_click_norm',lambda *a,**kw:pytest.fail('unready map clicked'))
    out=maps.town_pixel_click_npc(cfg,win)
    assert isinstance(out,dict)
    assert 'ok' in out
    assert out.get('ok') is False
