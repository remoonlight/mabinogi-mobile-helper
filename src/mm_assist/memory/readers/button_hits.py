"""IL2CPP 只读：枚举当前堆内按钮控制体的触发矩形。

路径：
- TweeningButtonControl.raycastTargetRect / TweeningToggleButtonControl.buttonRect（托管 Rect）
- ButtonControl → UISlot.Raw / RaycastTarget → Graphic.m_RectTransform → m_CachedPtr
  再对 native 指针做启发式 float 扫描，筛客户区内合理框

配置：`knowledge/ui/config/il2cpp_button_hits.json`
探针：`python -m mm_assist.tools.il2cpp_button_hits_probe`
"""

from __future__ import annotations

import json
import time
import struct
import math
import numpy as np
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mm_assist.memory.il2cpp import (
    parse_int,
    resolve_klass,
    scan_klass_objects_multi,
)
from mm_assist.memory.process import (
    MemorySnapshot, read_mem, read_identity, find_game_pid,
    ProcessReader,
    read_floats,
    read_ptr,
    read_u8,
)

from mm_assist.knowledge_paths import BUTTON_HITS_JSON


def geometry_offsets(snapshot):
    if not hasattr(snapshot,'_geometry_offsets'):
        snapshot._geometry_offsets=load_config()['offsets']
    return snapshot._geometry_offsets


def _overlay_pose(snapshot,matrices,parents,current):
    if not hasattr(snapshot,'_overlay_poses'):snapshot._overlay_poses={}
    key=(matrices,parents,current);cache=snapshot._overlay_poses
    if key not in cache:
        pose=np.array(struct.unpack('<12f',snapshot.read(matrices+48*current,48))).reshape(3,4)
        if not np.isfinite(pose).all() or abs(np.linalg.norm(pose[1])-1)>.05:raise ValueError('pose')
        if min(abs(pose[2,:2]))<1e-6 or max(abs(pose[2,:3]))>1e4:raise ValueError('pose scale')
        qx,qy,qz,qw=pose[1]
        rotation=np.array([[1-2*(qy*qy+qz*qz),2*(qx*qy-qz*qw),2*(qx*qz+qy*qw)],
            [2*(qx*qy+qz*qw),1-2*(qx*qx+qz*qz),2*(qy*qz-qx*qw)],
            [2*(qx*qz-qy*qw),2*(qy*qz+qx*qw),1-2*(qx*qx+qy*qy)]])
        cache[key]=(pose[2,:3],rotation.T,pose[0,:3],struct.unpack('<i',snapshot.read(parents+4*current,4))[0])
    return cache[key]


def overlay_rect(snapshot,rect_transform,canvas,width,height,*,offsets=None,allow_outside=False,min_size=4):
    try:
        off=offsets or geometry_offsets(snapshot)
        def p(obj,key):return struct.unpack('<Q',snapshot.read(obj+off[key],8))[0] if obj else 0
        native=p(rect_transform,'UnityObject.m_CachedPtr');canvas=p(canvas,'UnityObject.m_CachedPtr')
        if not native or not canvas or not 100<=min(width,height)<=max(width,height)<=16384:return None
        seen=set()
        while canvas:
            if canvas in seen or len(seen)>=64:return None
            seen.add(canvas);parent=p(canvas,'Canvas.parent')
            if not parent:break
            canvas=parent
        if snapshot.read(canvas+off['Canvas.render_mode'],4)!=b'\0'*4:return None
        if snapshot.read(native+off['Transform.rect_dirty'],1)!=b'\0':return None
        access=struct.unpack('<Qi',snapshot.read(native+off['Transform.access'],12))
        hierarchy,current=access
        if not hierarchy or snapshot.read(hierarchy+off['Hierarchy.job'],8)!=b'\0'*8:return None
        matrices=p(hierarchy,'Hierarchy.matrices');parents=p(hierarchy,'Hierarchy.parents')
        x,y,w,h=struct.unpack('<4f',snapshot.read(native+off['Transform.rect'],16))
        if not all(math.isfinite(v) for v in (x,y,w,h)) or min(w,h)<=0:return None
        points=np.array([[x,y,0],[x+w,y,0],[x,y+h,0],[x+w,y+h,0]],dtype=float);seen=set()
        while current>=0:
            if current in seen or len(seen)>=128 or current>=100000:return None
            seen.add(current)
            scale,rotation,position,current=_overlay_pose(snapshot,matrices,parents,current)
            points=(points*scale)@rotation+position
        x0,y0,x1,y1=min(points[:,0]),height-max(points[:,1]),max(points[:,0]),height-min(points[:,1])
        if not np.isfinite(points).all():return None
        if not allow_outside and (min(x0,y0)<0 or x1>width+1 or y1>height+1):return None
        if min(x1-x0,y1-y0)<min_size:return None
        return [float(v) for v in (x0,y0,x1-x0,y1-y0)]
    except (OSError,ValueError,TypeError,KeyError,struct.error):return None


def default_config_path(knowledge_root: Path | None = None) -> Path:
    if knowledge_root is None:
        return BUTTON_HITS_JSON
    return Path(knowledge_root) / "ui" / "config" / "il2cpp_button_hits.json"


def load_config(path: Path | None = None) -> dict[str, Any]:
    p = path or default_config_path()
    raw = json.loads(p.read_text(encoding="utf-8-sig"))
    offs = {k: parse_int(v) for k, v in (raw.get("offsets") or {}).items()}
    tis = {k: parse_int(v) for k, v in (raw.get("typeinfo_rva") or {}).items()}
    return {
        "path": p,
        "typeinfo_rva": tis,
        "offsets": offs,
        "world_geometry_builds": raw.get('world_geometry_builds',[]),
        "mmml_visibility_builds": raw.get('mmml_visibility_builds',[]),
        "native_rect_probe_offsets": [
            int(x) for x in (raw.get("native_rect_probe_offsets") or [])
        ],
        "max_hits": int(raw.get("max_hits") or 512),
    }


@dataclass
class HitRect:
    x: float
    y: float
    w: float
    h: float
    space: str

    def as_list(self) -> list[float]:
        return [self.x, self.y, self.w, self.h]

    def plausible_client(self, cw: float, ch: float) -> bool:
        if self.w < 4 or self.h < 4 or self.w > cw or self.h > ch:
            return False
        if self.x < -40 or self.y < -40:
            return False
        if self.x + self.w > cw + 40 or self.y + self.h > ch + 40:
            return False
        return True


def _rect_dict(rect):
    if not rect:return None
    return {
        "x": round(rect.x, 2),
        "y": round(rect.y, 2),
        "w": round(rect.w, 2),
        "h": round(rect.h, 2),
        "space": rect.space,
        "xywh": [round(v, 2) for v in rect.as_list()],
    }


@dataclass
class ButtonHit:
    kind: str
    address: int
    interactable: bool | None = None
    enabled: bool | None = None
    raycast_target: bool | None = None
    rect: HitRect | None = None
    rect_source: str | None = None
    graphic: int | None = None
    rect_transform: int | None = None
    native_ptr: int | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "kind": self.kind,
            "address": hex(self.address),
            "interactable": self.interactable,
            "enabled": self.enabled,
            "raycast_target": self.raycast_target,
            "rect_source": self.rect_source,
            "graphic": hex(self.graphic) if self.graphic else None,
            "rect_transform": hex(self.rect_transform) if self.rect_transform else None,
            "native_ptr": hex(self.native_ptr) if self.native_ptr else None,
            "notes": self.notes,
        }
        d["rect"] = _rect_dict(self.rect)
        return d


def _read_rect(hproc, addr: int) -> HitRect | None:
    fs = read_floats(hproc, addr, 4)
    if not fs or len(fs) < 4:
        return None
    x, y, w, h = (float(fs[0]), float(fs[1]), float(fs[2]), float(fs[3]))
    if any(v != v or abs(v) > 1e7 for v in (x, y, w, h)):
        return None
    return HitRect(x, y, w, h, "unknown")


def _score_client_rect(r: HitRect, cw: float, ch: float) -> float:
    if not r.plausible_client(cw, ch):
        return -1.0

    area = r.w * r.h
    full = cw * ch
    if area > 0.85 * full:
        return 0.1
    score = 1.0
    if 16 <= r.w <= 400 and 16 <= r.h <= 200:
        score += 1.0
    if 0 <= r.x and 0 <= r.y and r.x + r.w <= cw and r.y + r.h <= ch:
        score += 1.5
    return score


def _read_local_rect_native(hproc, native: int) -> HitRect | None:
    """Unity RectTransform native 缓存 rect：本机构造为 +0xB8 (x,y,w,h)。"""
    if not native or native < 0x10000:
        return None
    base = native & ~7
    r = _read_rect(hproc, base + 0xB8)
    if r is None:
        return None
    if r.w < 2 or r.h < 2 or r.w > 4000 or r.h > 4000:
        return None
    if any(v != v for v in (r.x, r.y, r.w, r.h)):
        return None
    r.space = "local"
    return r


def _probe_native_rect(
    hproc,
    native: int,
    *,
    cw: float,
    ch: float,
    offsets: list[int],
) -> tuple[HitRect | None, str | None]:
    """优先读已验证的 local rect@+0xB8；其余 offset 仅作屏幕框候选。"""
    local = _read_local_rect_native(hproc, native)
    if local is not None:

        if local.plausible_client(cw, ch) and local.x >= 0 and local.y >= 0:
            local.space = "client_px"
            return local, "native+0xb8"
        return local, "native+0xb8"
    if not native or native < 0x10000:
        return None, None
    base = native & ~7
    best: HitRect | None = None
    best_score = -1.0
    best_off: int | None = None
    for off in offsets:
        if off == 0xB8:
            continue
        r = _read_rect(hproc, base + off)
        if r is None:
            continue
        r.space = "client_px"
        sc = _score_client_rect(r, cw, ch)
        if sc > best_score:
            best_score = sc
            best = r
            best_off = off
    if best is None or best_score < 2.0:
        return None, None
    return best, f"native+0x{best_off:x}"


def _resolve_graphic_from_button(
    hproc, btn: int, offs: dict[str, int]
) -> tuple[int | None, list[str]]:
    notes: list[str] = []

    slot = read_ptr(hproc, btn + offs["ButtonControl.RaycastTarget"])
    if slot:
        raw = read_ptr(hproc, slot + offs["UISlot.Raw"])
        if raw:
            notes.append("via_RaycastTarget_slot")
            return raw, notes

    ui_slot = read_ptr(hproc, btn + offs["ButtonControl.uiSlot"])
    if not ui_slot:
        notes.append("no_uiSlot")
        return None, notes
    button_slot = read_ptr(hproc, ui_slot + offs["UISlot.Raw"])
    if not button_slot:
        notes.append("no_ButtonSlot")
        return None, notes
    graphic = read_ptr(hproc, button_slot + offs["ButtonSlot.RaycastTarget"])
    if graphic:
        notes.append("via_ButtonSlot.RaycastTarget")
    else:
        notes.append("no_graphic")
    return graphic, notes


def _rect_from_graphic(
    hproc,
    graphic: int,
    offs: dict[str, int],
    *,
    cw: float,
    ch: float,
    native_offsets: list[int],
) -> tuple[HitRect | None, str | None, int | None, int | None]:
    rt = read_ptr(hproc, graphic + offs["Graphic.m_RectTransform"])
    if not rt:
        rt = read_ptr(hproc, graphic + offs["UIBehaviour.rectTransformCached"])
    native = None
    if rt:
        native = read_ptr(hproc, rt + offs["UnityObject.m_CachedPtr"])

    clip = _read_rect(hproc, graphic + offs["MaskableGraphic.previousClipRect"])
    valid = read_u8(hproc, graphic + offs["MaskableGraphic.previousValidRect"])
    if clip and valid == 1:
        clip.space = "clip"
        if clip.plausible_client(cw, ch):
            clip.space = "client_px"
            return clip, "MaskableGraphic.previousClipRect", rt, native
    if native:
        rect, src = _probe_native_rect(
            hproc, native, cw=cw, ch=ch, offsets=native_offsets
        )
        if rect:
            return rect, src, rt, native
    return None, None, rt, native


@dataclass
class ButtonHitsFrame:
    pid: int
    gameassembly: int
    client_w: int
    client_h: int
    age_ms: float
    buttons: list[ButtonHit] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    scan_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        with_rect = sum(1 for b in self.buttons if b.rect)
        return {
            "pid": self.pid,
            "gameassembly": hex(self.gameassembly),
            "client": [self.client_w, self.client_h],
            "age_ms": round(self.age_ms, 1),
            "button_count": len(self.buttons),
            "with_rect_count": with_rect,
            "scan_counts": self.scan_counts,
            "errors": self.errors,
            "buttons": [b.to_dict() for b in self.buttons],
        }


class Il2CppButtonHitsReader(ProcessReader):
    def __init__(self, *, config_path: Path | None = None) -> None:
        self._cfg = load_config(config_path)
        super().__init__()

    def client_rects(self,graphics,*,client_w=1920,client_h=1440):
        from mm_assist.memory.il2cpp import ui_memory_read_slot
        if not graphics or len(graphics)>64:return None
        with ui_memory_read_slot(timeout_s=.25) as acquired:
            if not acquired:return None
            try:
                if not self._ensure():return None
                binding=(self._h,self._pid,self._ga);before=read_identity(self._h,self._pid)
                if before.get('build_id') not in self._cfg.get('world_geometry_builds',()):return None
                if find_game_pid()!=self._pid:return None
                snapshot=MemorySnapshot(self._h,deadline=time.perf_counter()+.18,reader=read_mem)
                off=self._cfg['offsets'];rects={}
                def p(obj,key):return struct.unpack('<Q',snapshot.read(obj+off[key],8))[0] if obj else 0
                def named(obj,expected):
                    klass=struct.unpack('<Q',snapshot.read(obj,8))[0]
                    return snapshot.read(p(klass,'klass.name'),128).split(b'\0')[0].decode('ascii')==expected
                for graphic in dict.fromkeys(graphics):
                    if not named(graphic,'NonDrawingGraphic'):return None
                    native=p(graphic,'UnityObject.m_CachedPtr')
                    if snapshot.read(native+off['NativeBehaviour.active'],1)!=b'\1':return None
                    if snapshot.read(graphic+off['Graphic.m_RaycastTarget'],1)!=b'\1':return None
                    rt=p(graphic,'Graphic.m_RectTransform') or p(graphic,'UIBehaviour.rectTransformCached')
                    canvas=p(graphic,'Graphic.m_Canvas')
                    if not named(rt,'RectTransform') or not named(canvas,'Canvas'):return None
                    rect=overlay_rect(snapshot,rt,canvas,client_w,client_h,offsets=off)
                    if rect is None:return None
                    rects[graphic]=rect
                if (not snapshot.validate() or binding!=(self._h,self._pid,self._ga)
                        or read_identity(self._h,self._pid)!=before or find_game_pid()!=self._pid):return None
                return {'screen_size':[client_w,client_h],'rects':rects,'game_pid':self._pid,
                        'process_identity':before,'src':'unity_transform'}
            except (OSError,ValueError,TypeError,KeyError,struct.error):return None

    def capture(
        self,
        *,
        client_w: int = 1920,
        client_h: int = 1440,
        max_hits: int | None = None,
    ) -> ButtonHitsFrame | None:
        if not self._ensure():
            return None
        assert self._h and self._ga and self._pid
        offs = self._cfg["offsets"]
        tis = self._cfg["typeinfo_rva"]
        native_offs = self._cfg["native_rect_probe_offsets"]
        limit = int(max_hits or self._cfg["max_hits"])
        t0 = time.perf_counter()
        errors: list[str] = []
        klasses: dict[str, int] = {}
        for name, rva in tis.items():
            klass = resolve_klass(self._h, self._ga, rva)
            if not klass:
                errors.append(f"klass_missing:{name}")
                continue
            klasses[name] = klass
        if not klasses:
            self.last_error = "no_klasses"
            return None
        objs = scan_klass_objects_multi(
            self._h, klasses, max_hits=limit, chunk=1024 * 1024
        )
        buttons: list[ButtonHit] = []
        for kind, addrs in objs.items():
            for addr in addrs:
                hit = ButtonHit(kind=kind, address=addr)
                if kind == "ButtonControl":
                    ib = read_u8(self._h, addr + offs["ButtonControl.interactable"])
                    en = read_u8(self._h, addr + offs["ButtonControl.enabled"])
                    hit.interactable = bool(ib) if ib in (0, 1) else None
                    hit.enabled = bool(en) if en in (0, 1) else None
                    graphic, notes = _resolve_graphic_from_button(self._h, addr, offs)
                    hit.notes.extend(notes)
                    hit.graphic = graphic
                    if graphic:
                        rt_flag = read_u8(
                            self._h, graphic + offs["Graphic.m_RaycastTarget"]
                        )
                        hit.raycast_target = (
                            bool(rt_flag) if rt_flag in (0, 1) else None
                        )
                elif kind in ("TweeningButtonControl", "TweeningToggleButtonControl"):
                    toggle = kind == "TweeningToggleButtonControl"
                    ib = read_u8(self._h, addr + offs[f"{kind}.{'interactable' if toggle else 'Interactable'}"])
                    hit.interactable = bool(ib) if ib in (0, 1) else None
                    rect_key = f"{kind}.{'buttonRect' if toggle else 'raycastTargetRect'}"
                    managed = _read_rect(self._h, addr + offs[rect_key])
                    if managed:
                        managed.space = "local"
                        hit.rect = managed
                        hit.rect_source = rect_key
                        if managed.plausible_client(float(client_w), float(client_h)):
                            managed.space = "client_px"
                    if not toggle:
                        slot = read_ptr(self._h, addr + 0x10)
                        if slot:
                            raw = read_ptr(self._h, slot + offs["UISlot.Raw"])
                            if raw:
                                hit.graphic = read_ptr(self._h, raw + 0x18)
                if hit.graphic:
                    rect, src, rt, native = _rect_from_graphic(
                        self._h, hit.graphic, offs, cw=float(client_w),
                        ch=float(client_h), native_offsets=native_offs,
                    )
                    hit.rect_transform = rt
                    hit.native_ptr = native
                    if kind == "ButtonControl" or rect and (hit.rect is None or hit.rect.space != "client_px"):
                        hit.rect = rect
                        hit.rect_source = src
                buttons.append(hit)
        age = (time.perf_counter() - t0) * 1000.0
        return ButtonHitsFrame(
            pid=self._pid,
            gameassembly=self._ga,
            client_w=client_w,
            client_h=client_h,
            age_ms=age,
            buttons=buttons,
            errors=errors,
            scan_counts={k: len(v) for k, v in objs.items()},
        )


__all__ = [
    "ButtonHit",
    "ButtonHitsFrame",
    "HitRect",
    "Il2CppButtonHitsReader",
    "default_config_path",
    "load_config",
]
