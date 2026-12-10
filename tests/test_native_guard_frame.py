from types import SimpleNamespace as NS

import numpy as np
import pytest

from mm_assist.life_plan import game_stop as stops
from mm_assist.life_plan.game_stop import _capture as capture_client_geometry
from test_network_wait import waiting
from test_network_retry import scene as retry_scene


def test_regular_stop_guard_reads_client_geometry_without_capturing(monkeypatch):
    win=NS(width=1920,height=1440,hwnd=123);calls=[]
    monkeypatch.setattr('mm_assist.perception.game_frame.ensure_game_frame',lambda *a,**kw:calls.append(kw) or win)
    monkeypatch.setattr('mm_assist.nav.map_atlas._grab_navigation_client',lambda *a:pytest.fail('regular native guard captured pixels'))
    area=capture_client_geometry(None,win)
    assert area.shape==(1440,1920) and calls==[{'persist':False}]


def test_native_stop_reader_accepts_geometry_without_pixel_storage(monkeypatch):
    calls=[]
    monkeypatch.setattr(stops,'_native_stop_fact',lambda:calls.append('native') or {'windows':[],'popups':[]})
    assert stops.detect_game_stop(NS(shape=(1440,1920)))==()
    assert calls==['native']


@pytest.mark.parametrize('shape',[(),(100,1920),(1440,False),(1440,20000)])
def test_invalid_native_guard_client_dimensions_stop_before_memory_read(monkeypatch,shape):
    monkeypatch.setattr(stops,'_native_stop_fact',lambda:pytest.fail('invalid client area queried memory'))
    with pytest.raises(stops.FrameUnavailable):stops.detect_game_stop(NS(shape=shape))


def test_stop_evidence_still_captures_original_pixels(monkeypatch,tmp_path):
    from mm_assist.life_plan import anomalies
    image=np.zeros((1440,1920,3),np.uint8);calls=[]
    win=NS(hwnd=123);state=NS(life_started_at=10,current=NS(id='p1',title='test',kind='feed'),pending_action=None,gather_pending_id='',paused=True)
    monkeypatch.setattr(stops,'_capture_evidence',lambda cfg,w:calls.append((cfg,w)) or image,raising=False)
    monkeypatch.setattr('mm_assist.platform.capture.save_capture',lambda pixels,*a,**kw:calls.append(pixels is image) or tmp_path/'stop.png')
    monkeypatch.setattr('mm_assist.perception.state_ui.read_state_ui',lambda:None)
    monkeypatch.setattr(anomalies,'log_life_anomaly',lambda **kw:None)
    stops.GameStopWatch(None,win,state)._evidence(NS(shape=(1440,1920)),('runtime',),'native stop',state)
    assert calls==[(None,win),True]
    assert (tmp_path/'stop.json').exists()


def test_native_geometry_network_wait_preserves_current_plan(waiting,monkeypatch):
    w=waiting;area=stops.ClientGeometry((1440,1920));seen=[]
    monkeypatch.setattr(stops,'_capture',lambda *a:area)
    monkeypatch.setattr('mm_assist.perception.network_toast.network_unstable',lambda *a,**kw:w.clock[0]<4)
    @stops.guard_life_pump
    def work(*a):
        watch=stops._WATCH.get()
        seen.append((watch.network_wait_s,watch.network_after_frame,watch.state.current.id))
    work(None,NS(hwnd=123))
    assert seen==[(4.,area,'p1')]


def test_native_geometry_retry_keeps_guarded_five_second_click(retry_scene,monkeypatch):
    from test_network_retry import run
    scene=retry_scene;area=stops.ClientGeometry(scene.frame.shape[:2])
    def observe(*a):
        scene.network[0]={**scene.native,'present':not bool(scene.clicks)}
        return area
    monkeypatch.setattr(stops,'_capture',observe)
    monkeypatch.setattr(stops,'_capture_evidence',lambda *a:scene.frame)
    assert run(scene)==[] and len(scene.clicks)==1
    assert scene.clicks[0][0]==pytest.approx(5.)
