import time

import pytest

from mm_assist.memory.process import MemorySnapshot
from mm_assist.memory.readers import button_hits
from test_overlay_rect import arena


def fresh(view):
    return MemorySnapshot(1,reader=view.reader,deadline=time.perf_counter()+3)


def test_repeated_rectangles_share_config_only_inside_one_snapshot(monkeypatch):
    view,put,source,rt,canvas,*_=arena()
    original=button_hits.load_config;calls=[]
    def load():
        calls.append(True)
        return original()
    monkeypatch.setattr(button_hits,'load_config',load)
    first=button_hits.overlay_rect(view,rt,canvas,1920,1440)
    assert first==pytest.approx([900,1296,120,76.8],abs=.001)
    assert view.validate()
    assert button_hits.overlay_rect(view,rt,canvas,1920,1440)==first
    assert len(calls)==1
    assert button_hits.overlay_rect(fresh(view),rt,canvas,1920,1440)==first
    assert len(calls)==2


def test_explicit_offsets_do_not_open_the_default_config(monkeypatch):
    view,put,source,rt,canvas,*_=arena()
    offsets=button_hits.load_config()['offsets']
    monkeypatch.setattr(button_hits,'load_config',lambda:pytest.fail('default config with explicit offsets'))
    assert button_hits.overlay_rect(view,rt,canvas,1920,1440,offsets=offsets)==pytest.approx([900,1296,120,76.8],abs=.001)
    assert view.validate()


def test_next_snapshot_uses_its_current_config(monkeypatch):
    view,put,source,rt,canvas,*_=arena()
    original=button_hits.load_config;changed=False
    def load():
        config=original()
        if changed:config['offsets']['Canvas.render_mode']+=4
        return config
    monkeypatch.setattr(button_hits,'load_config',load)
    assert button_hits.overlay_rect(view,rt,canvas,1920,1440)
    changed=True
    assert button_hits.overlay_rect(fresh(view),rt,canvas,1920,1440) is None


def test_moving_pose_invalidates_old_snapshot_and_is_fresh_in_the_next():
    view,put,source,rt,canvas,native,hierarchy,matrices,parents=arena()
    first=button_hits.overlay_rect(view,rt,canvas,1920,1440)
    assert first
    x=source['chain'][0]['pose'][0][0]
    put(matrices+48*source['index'],'<f',x+10)
    assert not view.validate()
    current=fresh(view);second=button_hits.overlay_rect(current,rt,canvas,1920,1440)
    assert second and second!=first and current.validate()


@pytest.mark.parametrize('change',['dirty','job','cycle'])
def test_cached_pose_cannot_hide_geometry_changes_from_validation(change):
    view,put,source,rt,canvas,native,hierarchy,matrices,parents=arena()
    assert button_hits.overlay_rect(view,rt,canvas,1920,1440)
    if change=='dirty':put(native+0xf1,'<B',1)
    elif change=='job':put(hierarchy,'<Q',1)
    else:put(parents+source['index']*4,'<i',source['index'])
    assert not view.validate()
    assert button_hits.overlay_rect(fresh(view),rt,canvas,1920,1440) is None


def button_arena(monkeypatch):
    from test_native_network_retry import arena as recorded
    source,o,put=recorded(monkeypatch)
    return source,o,put,next(iter(source['fact']['buttons'].items()))


def test_native_buttons_keep_one_offset_layout_within_a_snapshot(monkeypatch):
    from mm_assist.memory.readers.living_skill_ui import _button
    source,o,put,_=button_arena(monkeypatch)
    original=button_hits.load_config;calls=[]
    def load():
        config=original();calls.append(True)
        if len(calls)>1:config['offsets']['Graphic.m_RaycastTarget']+=1
        return config
    monkeypatch.setattr(button_hits,'load_config',load)
    for _ in range(2):
        for label,expected in source['fact']['buttons'].items():
            assert _button(o,expected['control'],1920,1440,caption=label)=={label:expected}
    assert len(calls)==1 and o.snapshot.validate()


def test_next_button_snapshot_loads_current_offsets(monkeypatch):
    from mm_assist.memory.readers.living_skill_ui import _Objects,_button
    source,o,put,(label,expected)=button_arena(monkeypatch)
    original=button_hits.load_config;changed=False;calls=[]
    def load():
        config=original();calls.append(True)
        if changed:config['offsets']['Graphic.m_RaycastTarget']+=1
        return config
    monkeypatch.setattr(button_hits,'load_config',load)
    assert _button(o,expected['control'],1920,1440,caption=label)=={label:expected}
    changed=True
    assert _button(o,expected['control'],1920,1440,caption=label)=={label:expected}
    current=_button(_Objects(fresh(o.snapshot)),expected['control'],1920,1440,caption=label)
    assert not current or not current[label]['present']
    assert len(calls)==2 and o.snapshot.validate()


@pytest.mark.parametrize('change',['raycast','active','interactable','rect_dirty'])
def test_button_layout_cache_still_rechecks_current_memory(monkeypatch,change):
    from mm_assist.memory.readers.living_skill_ui import _Objects,_button
    source,o,put,(label,expected)=button_arena(monkeypatch)
    assert _button(o,expected['control'],1920,1440,caption=label)=={label:expected}
    off=button_hits.geometry_offsets(o.snapshot);graphic=expected['graphic']
    if change=='raycast':put(graphic+off['Graphic.m_RaycastTarget'],'<B',0)
    elif change=='active':put(o.ptr(graphic+0x10)+off['NativeBehaviour.active'],'<B',0)
    elif change=='interactable':put(o.field(expected['control'],'interactable'),'<B',0)
    else:
        rect=o.ptr(graphic+off['Graphic.m_RectTransform'])
        put(o.ptr(rect+0x10)+off['Transform.rect_dirty'],'<B',1)
    assert not o.snapshot.validate()
    current=_button(_Objects(fresh(o.snapshot)),expected['control'],1920,1440,caption=label)
    assert not current or not current[label]['usable']
