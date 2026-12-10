import json
import struct
import time
from pathlib import Path

import pytest
from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers import button_hits


def arena():
    source=json.loads((Path(__file__).parent/'fixtures/prefab_controls/confirm_rect_20261206.json').read_text())
    data={};rt=0x10000;native=0x11000;canvas=0x12000;canvas_native=0x13000
    hierarchy=0x14000;matrices=0x100000;parents=0x300000
    def put(a,fmt,*values):data.update({a+i:v for i,v in enumerate(struct.pack(fmt,*values))})
    put(rt+0x10,'<Q',native);put(canvas+0x10,'<Q',canvas_native)
    put(canvas_native+0x1c8,'<Q',0);put(canvas_native+0x40,'<I',0)
    put(native+0x38,'<Qi',hierarchy,source['index']);put(native+0xb8,'<4f',*source['local_rect'])
    put(native+0xf1,'<B',0);put(hierarchy,'<Q',0)
    put(hierarchy+0x18,'<QQ',matrices,parents)
    chain=source['chain']
    for index,item in enumerate(chain):
        put(matrices+item['index']*48,'<12f',*(v for row in item['pose'] for v in row))
        put(parents+item['index']*4,'<i',chain[index+1]['index'] if index+1<len(chain) else -1)
    def read(h,a,n):
        return bytes(data[a+i] for i in range(n)) if all(a+i in data for i in range(n)) else None
    return MemorySnapshot(1,reader=read,deadline=time.perf_counter()+2),put,source,rt,canvas,native,hierarchy,matrices,parents


def test_outside_geometry_is_only_exposed_for_explicit_viewport_clipping():
    view,put,source,rt,canvas,native,*_=arena()
    put(native+0xb8,'<4f',-2000,-32,100,64)
    assert button_hits.overlay_rect(view,rt,canvas,1920,1440) is None
    rect=button_hits.overlay_rect(view,rt,canvas,1920,1440,allow_outside=True)
    assert rect[0]<0 and rect[2:]==pytest.approx([120,76.8],abs=.001)


@pytest.mark.parametrize('change',['camera','dirty','job','cycle','out_of_range','nan','quaternion','missing','zero_x','zero_y','huge_z'])
def test_unready_or_unsupported_transform_never_produces_screen_coordinates(change):
    view,put,source,rt,canvas,native,hierarchy,matrices,parents=arena()
    if change=='camera':put(0x13000+0x40,'<I',1)
    elif change=='dirty':put(native+0xf1,'<B',1)
    elif change=='job':put(hierarchy,'<Q',1)
    elif change=='cycle':put(parents+source['index']*4,'<i',source['index'])
    elif change=='out_of_range':put(native+0x40,'<i',100000)
    elif change=='nan':put(matrices+source['index']*48,'<f',float('nan'))
    elif change=='quaternion':put(matrices+source['index']*48+16,'<4f',0,0,0,0)
    elif change.startswith('zero_'):put(matrices+source['index']*48+32+(4 if change=='zero_y' else 0),'<f',0)
    elif change=='huge_z':put(matrices+source['index']*48+40,'<f',1e5)
    else:put(rt+0x10,'<Q',0)
    assert button_hits.overlay_rect(view,rt,canvas,1920,1440) is None


@pytest.mark.parametrize('change',['none','hidden','not_raycast_target','wrong_type','process_changed','field_changed','old_build'])
def test_batch_api_binds_process_and_visible_graphics_before_publishing_positions(monkeypatch,change):
    view,put,source,rt,canvas,native,*_=arena()
    graphic=0x15000;graphic_native=0x16000
    for obj,klass,label,name in [(graphic,0x18000,0x19000,'NonDrawingGraphic'),
                                  (rt,0x1a000,0x1b000,'RectTransform'),(canvas,0x1c000,0x1d000,'Canvas')]:
        put(obj,'<Q',klass);put(klass+0x10,'<Q',label);put(label,'<128s',name.encode())
    put(graphic+0x10,'<Q',graphic_native);put(graphic_native+0x39,'<B',0 if change=='hidden' else 1)
    put(graphic+0x4a,'<B',0 if change=='not_raycast_target' else 1)
    put(graphic+0x60,'<Q',rt);put(graphic+0x70,'<Q',canvas)
    if change=='wrong_type':put(0x19000,'<128s',b'Wrong')
    reader=button_hits.Il2CppButtonHitsReader();reader._h=1;reader._pid=2;reader._ga=3
    monkeypatch.setattr(reader,'_ensure',lambda:True)
    monkeypatch.setattr(button_hits,'find_game_pid',lambda:2)
    calls=0
    def identity(*args):
        nonlocal calls
        calls+=1
        return {'build_id':'old' if change=='old_build' else 'tw-20261202-unity-b1ef9f51',
                'birth':2 if change=='process_changed' and calls>1 else 1}
    monkeypatch.setattr(button_hits,'read_identity',identity)
    original=view.reader;seen=0
    def read(h,a,n):
        nonlocal seen
        raw=original(h,a,n);address=graphic_native+0x39
        if raw is not None and a<=address<a+n:
            seen+=1
            if change=='field_changed' and seen>1:
                raw=bytearray(raw);raw[address-a]=0;return bytes(raw)
        return raw
    monkeypatch.setattr(button_hits,'read_mem',read)
    fact=reader.client_rects([graphic,graphic])
    if change=='none':
        assert fact['rects'][graphic]==pytest.approx([900,1296,120,76.8],abs=.001)
        assert len(fact['rects'])==1 and fact['src']=='unity_transform'
    else:assert fact is None
