"""虫料入口、详情和獲得方法识别。"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from mm_assist.config import ROOT

POTIONS = {'獨角仙': '強擊強化秘藥', '滴答螢火蟲': '連擊強化秘藥'}


def locate(frame: Any, key: str, *, roi=None, root: Path | None = None, memory_view=None):
    if frame is None:
        return None
    if key in {'obtain_button', 'insect_entry'}:
        profile, label = ('item_card', '獲得方法') if key == 'obtain_button' else ('obtain', '昆蟲採集')
        if not memory_view or memory_view.get('profile') != profile:
            return None
        from mm_assist.perception.process_sense import _memory_facility_button
        hit=_memory_facility_button(frame,memory_view,label,'')
        return tuple(hit['click_client']) if hit['ok'] else None
    return None


def phase(frame: Any, mat: str, *, root: Path | None = None, memory_view=None) -> str:
    if mat not in POTIONS or not memory_view:
        return ''
    profile = memory_view.get('profile')
    if profile == 'item_card' and memory_view.get('item_name') == mat:
        return 'card'
    if profile == 'obtain' and memory_view.get('item_name') == mat:
        return 'obtain'
    if profile == 'craft_recipe' and POTIONS[mat] in memory_view.get('texts', ()):
        return 'recipe'
    if profile == 'craft' and '道具' in memory_view.get('texts', ()):
        return 'items'
    return ''


def material_xy(frame: Any, mat: str, *, inventory: bool, root: Path | None = None, memory_view=None):
    if not memory_view or mat not in POTIONS:
        return None
    if inventory:
        if memory_view.get('profile') != 'inventory' or memory_view.get('category') != 3:
            return None
        label = mat
    else:
        if memory_view.get('profile') != 'craft_recipe' or POTIONS[mat] not in memory_view.get('texts', ()):
            return None
        label = '材料:' + mat
    from mm_assist.perception.process_sense import _memory_facility_button
    hit = _memory_facility_button(frame, memory_view, label, '')
    return tuple(hit['click_client']) if hit and hit.get('ok') else None


def items_down_anchor(frame: Any, *, root: Path | None = None, memory_view=None, key=None):
    if not memory_view or memory_view.get('profile')!='craft' or '道具' not in memory_view.get('texts',()):return None
    from mm_assist.perception.process_sense import _memory_facility_button
    keys=(key,) if key else ('items_excellent_bandage','items_high_bandage')
    labels={'items_excellent_bandage':'卓越繃帶','items_high_bandage':'高級繃帶'}
    for name in keys:
        label=labels.get(name)
        if key:
            rect=memory_view.get('positions',{}).get(label)
            if not rect:continue
            try:
                x,y,w,h=rect;vw,vh=memory_view['screen_size'];sh,sw=frame.shape[:2]
                if (any(type(v) not in (int,float) or not math.isfinite(v) for v in (x,y,w,h,vw,vh,sw,sh))
                        or min(w,h,vw,vh,sw,sh)<=0 or abs((sw/sh)/(vw/vh)-1)>.01):return None
                return name,(round((x+w/2)*sw/vw),round((y+h/2)*sh/vh))
            except (TypeError,ValueError,KeyError,AttributeError):return None
        hit=_memory_facility_button(frame,memory_view,label,'')
        if hit and hit.get('ok'):return name,tuple(hit['click_client'])
    return None


def items_down_points(frame: Any, *, root: Path | None = None, first: bool = True, memory_view=None):
    anchor = items_down_anchor(frame,root=root,memory_view=memory_view)
    if anchor is None:
        return None
    base = Path(root or ROOT)
    spec = json.loads((base/'knowledge/ui/config/process_navigation.json').read_text('utf-8'))['insect_items_list_down']
    x,y0,y1 = spec['x'],spec['start_y'],spec['end_y']
    rx,ry,rw,rh = spec['list_roi']
    if (spec['max_drags'] != 3 or any(isinstance(v,bool) or not isinstance(v,(int,float))
            or not math.isfinite(v) for v in (x,y0,y1,rx,ry,rw,rh))
            or not 0 <= rx < x < rx+rw <= 1 or not 0 <= ry < y1 < y0 < ry+rh <= 1):
        raise ValueError('invalid insect items-list drag configuration')
    h,w = frame.shape[:2]
    return int(w*x),int(h*y0),int(w*x),int(h*y1)
