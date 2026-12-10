"""当前本地角色坐标，经Framework与三源读数核对。"""

from __future__ import annotations

import json
import threading
import time
import struct
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mm_assist.memory.il2cpp import (
    module_base,
    parse_int,
    plausible_xy,
)
from mm_assist.memory.process import close_handle, find_game_pid, open_process, read_identity

from mm_assist.knowledge_paths import POSITION_JSON

DEFAULT_REL = POSITION_JSON

_SOURCE_MISMATCH_M = 8.0


_ORIGIN_JUNK_M = 0.5


def xy_dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def near_origin(
    xy: tuple[float, float], *, eps_m: float = _ORIGIN_JUNK_M
) -> bool:
    return abs(xy[0]) < eps_m and abs(xy[1]) < eps_m


def sources_disagree(
    primary_xy: tuple[float, float],
    transform_xy: tuple[float, float],
    *,
    mismatch_m: float = _SOURCE_MISMATCH_M,
) -> bool:
    return xy_dist(primary_xy, transform_xy) > mismatch_m

_DEFAULT_SOURCES = {
    "map_component": {
        "typeinfo_rva": 0x7B571C8,
        "xy_offset": 0x10,
        "layout": "xy_ff",
    },
    "transform_xz": {
        "typeinfo_rva": 0x7B42D08,
        "xyz_offset": 0x10,
        "layout": "xz_fff",
    },
    "inaccurate": {
        "typeinfo_rva": 0x7B3EFB8,
        "xy_offset": 0x10,
        "has_offset": 0x1C,
        "layout": "xy_ff",
    },
}


def default_path(knowledge_root: Path | None = None) -> Path:
    if knowledge_root is None:
        return POSITION_JSON
    return Path(knowledge_root) / "ui" / "config" / "il2cpp_position.json"


def load_config(path: Path | None = None) -> dict[str, Any]:
    p = path or default_path()
    cfg: dict[str, Any] = {
        "module": "GameAssembly.dll",
        "primary": "map_component",
        "sources": {k: dict(v) for k, v in _DEFAULT_SOURCES.items()},
    }
    if not p.is_file():
        return cfg
    raw = json.loads(p.read_text(encoding="utf-8"))
    cfg["module"] = str(raw.get("module") or cfg["module"])
    cfg["primary"] = str(raw.get("primary") or cfg["primary"])
    src_in = raw.get("sources") or {}
    for name, spec in src_in.items():
        if not isinstance(spec, dict):
            continue
        base = dict(cfg["sources"].get(name) or {})
        for k, v in spec.items():
            if k in ("typeinfo_rva", "xy_offset", "xyz_offset", "has_offset"):
                base[k] = parse_int(v)
            else:
                base[k] = v
        cfg["sources"][name] = base

    ti = raw.get("typeinfo_rva") or {}
    if "MapComponent" in ti and "map_component" in cfg["sources"]:
        cfg["sources"]["map_component"]["typeinfo_rva"] = parse_int(ti["MapComponent"])
    if "ControlObjectTransformComponent" in ti and "transform_xz" in cfg["sources"]:
        cfg["sources"]["transform_xz"]["typeinfo_rva"] = parse_int(
            ti["ControlObjectTransformComponent"]
        )
    if "ControlObjectLocationInaccurateUpTo1mComponent" in ti:
        cfg["sources"]["inaccurate"]["typeinfo_rva"] = parse_int(
            ti["ControlObjectLocationInaccurateUpTo1mComponent"]
        )
    return cfg


@dataclass
class Il2CppPos:
    x: float
    y: float
    addr: int
    pid: int
    source: str
    sc_addr: int | None = None
    age_ms: float = 0.0
    z: float | None = None


class Il2CppPositionReader:
    def __init__(self,path: Path | None=None):
        self.path=path or default_path();self._cfg=load_config(self.path)
        self._pid=None;self._h=None;self._ga=None;self._identity=None
        self._metadata=None;self._last_err='';self._closed=False
        self._lock=threading.RLock()

    @property
    def last_error(self):return self._last_err

    @property
    def resolving(self):return False

    @property
    def cached(self):return self._metadata is not None

    def _release(self):
        if self._h is not None:close_handle(self._h)
        self._h=None;self._pid=None;self._ga=None;self._identity=None;self._metadata=None

    def close(self):
        with self._lock:
            self._closed=True;self._release()

    def reload(self):
        with self._lock:
            self._release();self._cfg=load_config(self.path);self._closed=False

    def schedule_resolve(self,hwnd=None):
        return self.read(hwnd,allow_scan=False)

    def read(self,hwnd=None,*,force_rescan=False,allow_scan=True):
        from mm_assist.memory.il2cpp import ui_memory_read_slot
        started=time.perf_counter()
        if not self._lock.acquire(timeout=.25 if allow_scan else .05):
            self._last_err='busy';return None
        try:
            if self._closed:self._last_err='closed';return None
            pid=find_game_pid(hwnd=hwnd)
            if not pid:
                self._release();self._last_err='process_not_found';return None
            if pid!=self._pid or self._h is None:
                self._release();self._h=open_process(pid);self._pid=pid
                self._ga=module_base(pid,str(self._cfg['module']))
            if not self._ga:raise ValueError('gameassembly_not_found')
            before=read_identity(self._h,self._pid)
            if before!=self._identity or force_rescan:self._metadata=None
            self._identity=before
            with ui_memory_read_slot(timeout_s=.05) as acquired:
                if not acquired:self._last_err='busy';return None
                result=self._read_current(started)
            if read_identity(self._h,self._pid)!=before or find_game_pid(hwnd=hwnd)!=self._pid:
                self._release();self._last_err='process_binding_changed';return None
            if result is None:self._last_err='position_not_ready';return None
            result.age_ms=(time.perf_counter()-started)*1000
            self._last_err='';return result
        except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:
            self._release();self._last_err=str(exc);return None
        finally:self._lock.release()

    def _read_current(self,started):
        from mm_assist.memory.process import MemorySnapshot
        from mm_assist.memory.readers.living_skill_ui import _Objects
        from mm_assist.memory.readers.scene import load_config as scene_config
        from mm_assist.memory.readers.system_containers import current_components
        snapshot=MemorySnapshot(self._h,deadline=time.perf_counter()+.2);o=_Objects(snapshot)
        containers,components,metadata=current_components(snapshot,self._ga,
            parse_int(scene_config()['typeinfo_rva']['FrameworkSingleton']),
            ('MapComponent','ControlObjectTransformComponent','ControlObjectLocationInaccurateUpTo1mComponent'),metadata=self._metadata)
        coarse=components['ControlObjectLocationInaccurateUpTo1mComponent']
        if not o.flag(o.field(coarse,'hasControlObject')):return None
        map_address=o.field(components['MapComponent'],'<PlayerPosition>k__BackingField')
        map_xy=struct.unpack('<ff',o.raw(map_address,8))
        transform_address=components['ControlObjectTransformComponent']+int(self._cfg['sources']['transform_xz']['xyz_offset'])
        x,height,z=struct.unpack('<fff',o.raw(transform_address,12))
        coarse_address=o.field(coarse,'location');coarse_xy=struct.unpack('<ff',o.raw(coarse_address,8))
        if not math.isfinite(height) or not all(plausible_xy(*point) for point in (map_xy,(x,z),coarse_xy)):raise ValueError('position values')
        if sources_disagree(map_xy,(x,z)) or sources_disagree(map_xy,coarse_xy):raise ValueError('position sources disagree')
        if not snapshot.validate():return None
        self._metadata=metadata
        values={'map_component':(*map_xy,map_address,None),
                'transform_xz':(x,z,transform_address,height),'inaccurate':(*coarse_xy,coarse_address,None)}
        primary=self._cfg['primary']
        if primary not in values:raise ValueError('position source')
        px,py,address,vertical=values[primary]
        return Il2CppPos(x=px,y=py,z=vertical,addr=address,pid=self._pid,source=primary,sc_addr=containers)
