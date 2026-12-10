import pytest
from native_geometry import recorded_geometry
from mm_assist.life_plan.game_stop import ClientGeometry
from mm_assist.config import ROOT, AppConfig
from mm_assist.nav import map_atlas as maps
from mm_assist.platform.window import WindowInfo
from test_hud_map_native import model,visible,install_reader


def frame():
    img = recorded_geometry(ROOT / 'tests/fixtures/process_stance/map_open_stale_point.png')
    assert img is not None
    return img


def test_no_map_control_never_falls_back_to_calibrated_click(monkeypatch):
    img = ClientGeometry(frame().shape[:2])
    win = WindowInfo(0, 'fixture', 0, 0, img.shape[1], img.shape[0])
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **k: (win, img))
    monkeypatch.setattr(maps, '_focus_for_map_open', lambda *a: True)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    monkeypatch.setattr(maps, '_click_map_open', lambda *a, **k: pytest.fail('no observed control, no click'))
    out = maps.open_map(AppConfig(), win, skip_precheck=True)
    assert out.state == 'map_button_missing'


def test_observed_map_control_is_clicked_once_and_checked(monkeypatch,model):
    visible(model);install_reader(model,monkeypatch)
    img = frame()
    win = WindowInfo(0, 'fixture', 0, 0, img.shape[1], img.shape[0])
    clicks = []
    monkeypatch.setattr(maps, '_grab_map_frame', lambda *a, **k: (win, img))
    monkeypatch.setattr(maps, '_focus_for_map_open', lambda *a: True)
    monkeypatch.setattr('mm_assist.safety.input.release_mouse_buttons', lambda: None)
    monkeypatch.setattr(maps, '_click_map_open', lambda win, x, y, **k: clicks.append((x,y,k)) or 'ok')
    monkeypatch.setattr(maps, 'snap', lambda *a, **k: (win,img,[],None))
    maps.open_map(AppConfig(), win, skip_precheck=True)
    assert clicks == [(1870,204,{'hold_s':.10})]
