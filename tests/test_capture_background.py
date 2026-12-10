from native_geometry import synthetic_frame
import numpy as np
import pytest
from mm_assist.config import ROOT
from mm_assist.platform import window
from mm_assist.platform.capture import Grabber


@pytest.fixture
def scene(monkeypatch):
    folder=ROOT/'tests/fixtures/life_faults_20261020'
    wrong=synthetic_frame(folder/'capture_occluded.png')
    rendered=synthetic_frame(folder/'capture_rendered.png')
    assert wrong is not None and rendered is not None
    g=object.__new__(Grabber);g.method='auto';g._last_source=None
    monkeypatch.setattr(g,'_wgc_client',lambda _:None,raising=False)
    calls=[]
    def bitblt(*a,**kw):
        calls.append('bitblt')
        return wrong
    def printwindow(*a,**kw):
        calls.append('printwindow')
        return rendered
    monkeypatch.setattr(g,'_bitblt_client',bitblt)
    monkeypatch.setattr(g,'_printwindow_client',printwindow)
    monkeypatch.setattr(window,'is_foreground',lambda _:False)
    win=window.WindowInfo(1,'test',0,0,1920,1440)
    return g,win,wrong,rendered,calls


def test_background_capture_preserves_real_skill_detail_recognition(scene):
    from test_herb_detail_current import native_view
    from mm_assist.life_plan.node_inspect import compute_inspect
    g,win,wrong,rendered,calls=scene
    assert not np.array_equal(wrong,rendered)
    output=g.grab_client(win)
    assert compute_inspect(output,view=native_view())['node']=='gather_detail:淨淨蘑菇'
    assert output is rendered and calls==['printwindow']


@pytest.mark.parametrize('bad',[None,'black'])
def test_background_render_failure_never_falls_back_to_occluded_surface(scene,monkeypatch,bad):
    g,win,wrong,rendered,calls=scene
    monkeypatch.setattr(g,'_printwindow_client',lambda _:None if bad is None else np.zeros_like(rendered))
    with pytest.raises(RuntimeError):
        g.grab_client(win)
    assert 'bitblt' not in calls


def test_foreground_change_during_render_keeps_rendered_frame(scene,monkeypatch):
    g,win,wrong,rendered,calls=scene
    foreground=[True]
    monkeypatch.setattr(window,'is_foreground',lambda _:foreground[0])
    original=g._printwindow_client
    def render(*a,**kw):
        foreground[0]=False
        return original(*a,**kw)
    monkeypatch.setattr(g,'_printwindow_client',render)
    assert g.grab_client(win) is rendered
    assert not foreground[0] and calls==['printwindow']


def test_explicit_surface_backend_keeps_its_explicit_semantics(scene):
    g,win,wrong,rendered,calls=scene
    g.method='bitblt'
    assert g.grab_client(win) is wrong and calls==['bitblt']
