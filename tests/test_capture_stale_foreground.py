from native_geometry import synthetic_frame
import numpy as np
import pytest

from mm_assist.config import ROOT
from mm_assist.platform import capture, window
from mm_assist.life_plan.node_inspect import compute_inspect


@pytest.fixture
def scene(monkeypatch):
    def image(name):
        return synthetic_frame(ROOT / 'tests/fixtures/life_faults_20261023' / name)
    stale, rendered = image('dungeon_result.png'), image('wood_rendered.png')
    assert stale is not None and rendered is not None
    grabber = object.__new__(capture.Grabber)
    grabber.method, grabber._last_source = 'auto', None
    monkeypatch.setattr(grabber, '_wgc_client', lambda _: None, raising=False)
    calls = []
    def surface(*a, **kw):
        calls.append('bitblt')
        return stale
    def render(*a, **kw):
        calls.append('printwindow')
        return rendered
    monkeypatch.setattr(grabber, '_bitblt_client', surface)
    monkeypatch.setattr(grabber, '_printwindow_client', render)
    monkeypatch.setattr(window, 'is_foreground', lambda _: True)
    win = window.WindowInfo(1, 'game', 0, 0, 1919, 1440)
    return grabber, win, stale, rendered, calls


def test_auto_foreground_frame_preserves_actual_wood_facility_identity(scene):
    grabber, win, stale, rendered, calls = scene
    result = grabber.grab_client(win)
    from test_wood_facility_live_frame import _sample, _view
    _, native = _sample('wood')
    view = _view(native)
    assert compute_inspect(result, view=view)['node'] == 'facility:wood'
    assert result is rendered and calls == ['printwindow']


@pytest.mark.parametrize('bad', [None, 'black'])
def test_failed_render_does_not_use_old_nonblack_foreground_surface(scene, monkeypatch, bad):
    grabber, win, stale, rendered, calls = scene
    monkeypatch.setattr(grabber, '_printwindow_client',
        lambda _: None if bad is None else np.zeros_like(rendered))
    with pytest.raises(capture.CaptureUnavailable):
        grabber.grab_client(win)
    assert not calls


def test_explicit_bitblt_configuration_is_unchanged(scene):
    grabber, win, stale, rendered, calls = scene
    grabber.method = 'bitblt'
    assert grabber.grab_client(win) is stale and calls == ['bitblt']
