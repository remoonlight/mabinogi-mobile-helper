"""当前HUD组件的只读可见态、控件状态与客户区矩形。"""
from __future__ import annotations

import struct
import threading
import time
from dataclasses import dataclass,field
from pathlib import Path
from typing import Any

from mm_assist.memory.il2cpp import ui_memory_read_slot
from mm_assist.memory.process import ProcessReader,MemorySnapshot,read_identity,find_game_pid
from mm_assist.memory.readers.button_hits import HitRect,overlay_rect,load_config,default_config_path,_rect_dict
from mm_assist.memory.readers.ui_tree import default_priority_path,load_priority
from mm_assist.memory.readers.living_skill_ui import _Objects
from mm_assist.memory.readers.system_containers import current_entity_components

BUTTON_STATE = {0:"Invalid",1:"Show",2:"Hide",3:"Combat"}
SPECS = {
    'InventoryButtonUIComponent': 'Icon_Inventory',
    'MainMenuButtonUIComponent': 'Icon_Menu',
    'MainHudLeftBottomButtonUIComponent': 'Icon_Class_gstar_x2 / Icon_Crafting_x2',
    'MainHudTopRightButtonSetUIComponent': 'hud.end_cam (cameraButtonControl)',
}


@dataclass
class HudMainIconSnap:
    kind: str
    address: int
    icon_hint: str
    modular_visible: bool | None = None
    is_visible: bool | None = None
    button_state: str | None = None
    button_state_raw: int | None = None
    mhb_state: str | None = None
    button_addr: int | None = None
    interactable: bool | None = None
    enabled: bool | None = None
    rect: HitRect | None = None
    rect_source: str | None = None
    notes: list[str] = field(default_factory=list)
    active: bool | None = None
    usable: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "kind": self.kind,
            "address": hex(self.address),
            "icon_hint": self.icon_hint,
            "modular_visible": self.modular_visible,
            "is_visible": self.is_visible,
            "button_state": self.button_state,
            "button_state_raw": self.button_state_raw,
            "mhb_state": self.mhb_state,
            "button": hex(self.button_addr) if self.button_addr else None,
            "interactable": self.interactable,
            "enabled": self.enabled,
            "active": self.active,
            "usable": self.usable,
            "rect_source": self.rect_source,
            "notes": self.notes,
        }
        d["rect"] = _rect_dict(self.rect)
        return d


@dataclass
class HudMainIconsFrame:
    pid: int
    gameassembly: int
    client_w: int
    client_h: int
    age_ms: float
    icons: list[HudMainIconSnap] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "gameassembly": hex(self.gameassembly),
            "client_w": self.client_w,
            "client_h": self.client_h,
            "age_ms": round(self.age_ms, 1),
            "icons": [i.to_dict() for i in self.icons],
            "icon_count": len(self.icons),
            "with_rect": sum(1 for i in self.icons if i.rect is not None),
            "errors": self.errors,
        }


def _capture_frame(snapshot,ga,framework_rva,button_config,client_w,client_h,need_rect,metadata,*,pid=0):
    o=_Objects(snapshot)
    objects,_=current_entity_components(snapshot,ga,framework_rva,set(SPECS),metadata=metadata)
    frame=HudMainIconsFrame(pid,ga,client_w,client_h,0.)
    off=button_config['offsets']
    for kind,hint in SPECS.items():
        component,=objects[kind];ui=o.link(component,'ui',kind.removesuffix('Component'))
        snap=HudMainIconSnap(kind,component,hint)
        snap.modular_visible=o.flag(o.field(component,'isMainHudModularUIVisible'))
        camera=kind=='MainHudTopRightButtonSetUIComponent'
        if kind in ('InventoryButtonUIComponent','MainHudLeftBottomButtonUIComponent'):
            state=o.integer(o.field(component,'buttonState'))
            snap.button_state_raw=state;snap.button_state=BUTTON_STATE[state]
        else:snap.is_visible=o.flag(o.field(component,'isVisible'))
        if camera:button=o.link(ui,'cameraButtonControl','ButtonControl')
        else:
            control=o.link(ui,'buttonControl','MainHudButtonControl')
            snap.mhb_state=BUTTON_STATE[o.integer(o.field(control,'currentState'))]
            if snap.button_state is not None and snap.button_state!=snap.mhb_state:raise ValueError('hud state binding')
            button=o.link(control,'buttonControl','ButtonControl')
        snap.button_addr=button;snap.enabled=o.flag(o.field(button,'enabled'));snap.interactable=o.flag(o.field(button,'interactable'))
        raw=o.typed(o.ptr(o.link(button,'uiSlot','UISlot`1')+0x28),'ButtonSlot')
        graphic=o.link(raw,'RaycastTarget','NonDrawingGraphic')
        if o.ptr(o.link(button,'<RaycastTarget>k__BackingField','UISlot`1')+0x28)!=graphic:raise ValueError('hud ray binding')
        snap.active=o.flag(o.ptr(graphic+off['UnityObject.m_CachedPtr'])+off['NativeBehaviour.active'])
        raycast=o.flag(graphic+off['Graphic.m_RaycastTarget'])
        execute=o.field(button,'canExecuteNullable');can_execute=o.flag(execute+1) if o.flag(execute) else True
        blocked=o.flag(o.field(component,'blockButtonInput')) if kind in ('InventoryButtonUIComponent','MainHudLeftBottomButtonUIComponent') else False
        visible=snap.modular_visible and (snap.is_visible if snap.is_visible is not None else snap.button_state in ('Show','Combat'))
        snap.usable=visible and snap.active and snap.enabled and snap.interactable and raycast and can_execute and not blocked
        if need_rect and visible and snap.active:
            transform=o.typed(o.ptr(graphic+off['Graphic.m_RectTransform']) or o.ptr(graphic+off['UIBehaviour.rectTransformCached']),'RectTransform')
            canvas=o.typed(o.ptr(graphic+off['Graphic.m_Canvas']),'Canvas')
            rect=overlay_rect(snapshot,transform,canvas,client_w,client_h,offsets=off,allow_outside=True)
            if rect is None:raise ValueError('hud geometry')
            x,y,w,h=rect;left,top=max(0.,x),max(0.,y);right,bottom=min(client_w,x+w),min(client_h,y+h)
            if w>client_w or h>client_h:raise ValueError('hud oversized control')
            if min(right-left,bottom-top)<4:raise ValueError('hud outside client')
            snap.rect=HitRect(left,top,right-left,bottom-top,space='client');snap.rect_source='current_component'
        frame.icons.append(snap)
    return frame


class Il2CppHudMainIconsReader(ProcessReader):
    def __init__(self,*,priority_path:Path|None=None,button_hits_path:Path|None=None,max_per_kind:int=8):
        self._priority=load_priority(priority_path or default_priority_path())
        self._btn_cfg=load_config(button_hits_path or default_config_path())
        self._read_gate=threading.Lock();self._owner_lock=threading.Lock()
        self._epoch=0;self._owner_key=None;self._owner_metadata={}
        super().__init__()

    def close(self):
        with self._owner_lock:
            self._epoch+=1;self._owner_key=None;self._owner_metadata={}
            super().close()

    def capture(self,*,client_w:int=1920,client_h:int=1440,need_rect:bool=True,max_wall_s:float|None=None):
        started=time.perf_counter();budget=(15. if need_rect else 2.5) if max_wall_s is None else max(0.,float(max_wall_s))
        deadline=started+budget
        if not self._read_gate.acquire(blocking=False):return None
        try:
            if budget<=0 or not 100<=min(client_w,client_h)<=max(client_w,client_h)<=16384:return None
            with ui_memory_read_slot(timeout_s=min(.25,max(0.,deadline-time.perf_counter()))) as acquired:
                if not acquired:return None
                with self._owner_lock:
                    if not self._ensure():return None
                    binding=(self._h,self._pid,self._ga,self._epoch)
                if find_game_pid()!=self._pid:
                    self.close();self.last_error='selected_process_changed';return None
                identity=read_identity(self._h,self._pid)
                if identity.get('verified') is not True or identity.get('build_id') not in self._btn_cfg['world_geometry_builds']:return None
                snapshot=MemorySnapshot(self._h,deadline=deadline)
                key=(binding,identity);metadata=dict(self._owner_metadata) if self._owner_key==key else {}
                frame=_capture_frame(snapshot,self._ga,self._priority['FrameworkSingleton'],self._btn_cfg,client_w,client_h,need_rect,metadata,pid=self._pid)
                if (not snapshot.validate() or binding!=(self._h,self._pid,self._ga,self._epoch)
                        or read_identity(self._h,self._pid)!=identity or find_game_pid()!=self._pid
                        or time.perf_counter()>=deadline):return None
                with self._owner_lock:
                    if binding!=(self._h,self._pid,self._ga,self._epoch):return None
                    self._owner_key=key;self._owner_metadata=metadata;self.last_error=None
                    frame.age_ms=(time.perf_counter()-started)*1000
                    return frame
        except (OSError,ValueError,KeyError,TypeError,struct.error) as error:
            self.last_error=str(error);return None
        finally:self._read_gate.release()


def read_hud_ui(handle,ga,framework_rva,width,height,*,budget_s=.18,diagnostics=None,metadata=None):
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s)
    try:
        if not 100<=min(width,height)<=max(width,height)<=16384:raise ValueError('hud client size')
        frame=_capture_frame(snapshot,ga,framework_rva,load_config(default_config_path()),width,height,True,
            {} if metadata is None else metadata)
        if not snapshot.validate(diagnostics):return None
        labels=('背包','選單','快捷鈕','鏡頭');buttons={}
        for label,snap in zip(labels,frame.icons):
            buttons[label]={'present':snap.rect is not None,'usable':snap.usable is True,
                            'control':snap.button_addr,'rect':snap.rect.as_list() if snap.rect else None}
        return {'profile':'hud','src':'unity_prefab','screen_size':[width,height],'buttons':buttons,
                'identity':[value for snap in frame.icons for value in (snap.address,snap.button_addr)]}
    except (OSError,ValueError,KeyError,TypeError,struct.error) as error:
        if diagnostics is not None:diagnostics['error']=str(error)
        return None


def read_hud_map_ui(handle,ga,framework_rva,width,height,*,budget_s=.18,diagnostics=None,metadata=None):
    from mm_assist.memory.readers.inventory_ui import _graphic_hit
    snapshot=MemorySnapshot(handle,deadline=time.perf_counter()+budget_s);o=_Objects(snapshot)
    try:
        if not 100<=min(width,height)<=max(width,height)<=16384:raise ValueError('hud client size')
        owned,_=current_entity_components(snapshot,ga,framework_rva,{'MinimapUIComponent','MinimapUIVisibleComponent'},metadata=metadata)
        component,=owned['MinimapUIComponent'];visible,=owned['MinimapUIVisibleComponent']
        ui=o.link(component,'minimapUI','MinimapUI')
        if o.link(visible,'minimapUI')!=ui:raise ValueError('minimap owner binding')
        slot=o.link(ui,'uiSlot','MinimapUISlot');raw=o.link(slot,'<Button>k__BackingField','ButtonSlot')
        if o.text(o.link(raw,'ControlKeySheetId'))!='OpenMinimap':raise ValueError('minimap key')
        shown=all((o.flag(o.field(visible,'<IsVisible>k__BackingField')),
            o.flag(o.field(visible,'isVisibleByHUDUIVisibleByStep')),o.flag(o.field(ui,'isVisible'))))
        button=(_graphic_hit(o,raw,width,height) if shown else None) or {'present':False,'usable':False,'rect':None}
        if not snapshot.validate(diagnostics):return None
        return {'profile':'hud_map','src':'unity_prefab','screen_size':[width,height],
                'identity':[component,visible,ui,slot,raw],'buttons':{'地圖':button}}
    except (OSError,ValueError,KeyError,TypeError,struct.error) as error:
        if diagnostics is not None:diagnostics['error']=str(error)
        return None
