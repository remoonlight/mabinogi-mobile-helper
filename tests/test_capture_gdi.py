import ctypes
from types import SimpleNamespace as NS

import numpy as np
import pytest
from mm_assist.platform import capture


def test_normal_frame_does_not_compute_unneeded_full_image_deviation():
    class NormalFrame(np.ndarray):
        def std(self,*a,**k):pytest.fail('unneeded full-frame deviation ran')
    assert not capture._looks_black(np.full((48,64,3),32,np.uint8).view(NormalFrame))


def test_rect_capture_preserves_bgr_channels_and_owns_its_pixels():
    pixels=np.array([[[10,20,30,1],[40,50,60,255]],[[70,80,90,3],[100,110,120,0]]],np.uint8)
    requests=[]
    grabber=capture.Grabber.__new__(capture.Grabber)
    grabber._sct=NS(grab=lambda rect:requests.append(rect) or pixels)
    image=grabber.grab_rect(11,22,2,2)
    assert requests==[{'left':11,'top':22,'width':2,'height':2}]
    assert image.tolist()==[[[10,20,30],[40,50,60]],[[70,80,90],[100,110,120]]]
    assert image.dtype==np.uint8 and image.flags.c_contiguous
    pixels[:]=0
    assert image[1,1].tolist()==[100,110,120]


@pytest.mark.parametrize('values,black',[([0],True),([4],True),([5],False),([0,3],True),([0,4],False),([0,255],False)])
def test_blank_thresholds_keep_dark_content_distinct_from_blank(values,black):
    image=np.tile(np.array(values,np.uint8),192).reshape(-1,1)
    assert capture._looks_black(image) is black
    assert capture._looks_black(np.repeat(image[:,:,None],3,axis=2)) is black


class GDI:
    def __init__(self,fail):self.fail=fail;self.selected=99;self.events=[]
    def CreateCompatibleDC(self,dc):self.events.append('create_dc');return 0 if self.fail=='dc' else 2
    def CreateCompatibleBitmap(self,dc,w,h):self.events.append('create_bitmap');return 0 if self.fail=='bitmap' else 3
    def SelectObject(self,dc,bitmap):
        self.events.append(('select',bitmap))
        if self.fail=='select' and bitmap==3:return 0
        old=self.selected;self.selected=bitmap;return old
    def GetDIBits(self,dc,bitmap,start,h,buffer,info,mode):
        assert self.selected!=bitmap
        self.events.append('pixels')
        if self.fail=='pixels':return 0
        if self.fail=='partial':return h-1
        for i in range(len(buffer._obj)):buffer._obj[i]=i%256
        return h
    def DeleteObject(self,bitmap):
        assert self.selected!=bitmap
        self.events.append('delete_bitmap')
    def DeleteDC(self,dc):self.events.append('delete_dc')


@pytest.mark.parametrize('fail',['none','window_dc','dc','bitmap','select','draw','pixels','partial','exception'])
def test_capture_always_restores_selected_bitmap_and_releases_owned_gdi_handles(monkeypatch,fail):
    gdi=GDI(fail)
    def release(hwnd,dc):gdi.events.append('release_dc')
    user=NS(GetDC=lambda hwnd:0 if fail=='window_dc' else 1,ReleaseDC=release)
    monkeypatch.setattr(ctypes,'windll',NS(user32=user,gdi32=gdi))
    def draw(*args):
        gdi.events.append('draw')
        if fail=='exception':raise RuntimeError('draw failed')
        return fail!='draw'
    if fail=='exception':
        with pytest.raises(RuntimeError):capture._gdi_capture(7,4,3,draw)
    else:
        result=capture._gdi_capture(7,4,3,draw)
        if fail=='none':assert result.shape==(3,4,4) and result[0,0].tolist()==[0,1,2,3]
        else:assert result is None
    if fail!='window_dc':assert gdi.events[-1]=='release_dc'
    if fail not in ('window_dc','dc','bitmap','select'):
        assert gdi.events.index(('select',99))<gdi.events.index('delete_bitmap')<gdi.events.index('delete_dc')


@pytest.mark.parametrize('first_fails',[False,True])
def test_printwindow_keeps_native_frame_crop_and_its_own_retry_flags(monkeypatch,first_fails):
    from mm_assist.platform.window import WindowInfo
    gdi=GDI('none');flags=[]
    def window_rect(hwnd,rect):
        rect._obj.left=10;rect._obj.top=20;rect._obj.right=18;rect._obj.bottom=28
        return 1
    def draw(hwnd,dc,flag):
        flags.append(flag)
        return not (first_fails and len(flags)==1)
    user=NS(GetWindowDC=lambda h:1,ReleaseDC=lambda h,dc:None,
            GetWindowRect=window_rect,IsIconic=lambda h:False,PrintWindow=draw)
    monkeypatch.setattr(ctypes,'windll',NS(user32=user,gdi32=gdi))
    image=capture.Grabber.__new__(capture.Grabber)._printwindow_client(WindowInfo(7,'test',12,22,4,3))
    assert image.shape==(3,4,3) and image[0,0].tolist()==[72,73,74]
    assert flags==([2,0] if first_fails else [2])


def test_bitblt_keeps_client_frame_and_bitmap_cleanup(monkeypatch):
    from mm_assist.platform.window import WindowInfo
    gdi=GDI('none');calls=[]
    def draw(*args):calls.append(args);return 1
    gdi.BitBlt=draw
    user=NS(GetDC=lambda h:1,ReleaseDC=lambda h,dc:None)
    monkeypatch.setattr(ctypes,'windll',NS(user32=user,gdi32=gdi))
    image=capture.Grabber.__new__(capture.Grabber)._bitblt_client(WindowInfo(7,'test',10,20,4,3))
    assert image.shape==(3,4,3) and image[0,0].tolist()==[0,1,2]
    assert calls==[(2,0,0,4,3,1,0,0,0x00cc0020)]
