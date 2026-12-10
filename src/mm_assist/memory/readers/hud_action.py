"""IL2CPP 只读：HudAction 行动钮可见态 + ButtonControl 本地矩形。

链：
  HudActionUIComponent.IsVisible@0x42
  BasicHudActionButtonControl.baseControl@0x18 → BaseHudActionButtonControl
    .IsVisible@0x28 · .Button@0x38 → ButtonControl → Graphic → RectTransform local@+0xB8
  BasicHudActionButtonControl.ControlKeyId@0x40（ControlKeysSheetId.Id）

配置复用：
  knowledge/ui/config/il2cpp_ui_priority.json（TypeInfo）
  knowledge/ui/config/il2cpp_button_hits.json（ButtonControl 偏移）

"""

from __future__ import annotations

import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from mm_assist.memory.readers.button_hits import (
    HitRect,
    _rect_dict,
    _rect_from_graphic,
    _resolve_graphic_from_button,
    default_config_path as button_hits_config_path,
    load_config as load_button_hits_config,
)
from mm_assist.memory.readers.ui_tree import default_priority_path, load_priority
from mm_assist.memory.il2cpp import parse_int, resolve_klass, scan_klass_objects
from mm_assist.memory.process import ProcessReader, read_ptr, read_u8, read_u32


OFF_HA_UI_IS_VISIBLE = 0x42
OFF_HA_UI_IS_TWEENING = 0x43
OFF_HA_UI_NEED_UPDATE = 0x44
OFF_HA_UI_COOLDOWN = 0x70

OFF_BASIC_BASE_CONTROL = 0x18
OFF_BASIC_CONTROL_KEY_ID = 0x40

OFF_BASE_IS_VISIBLE = 0x28
OFF_BASE_BUTTON = 0x38


BUTTON_CONTROL_KINDS = (
    "BasicHudActionButtonControl",
    "CombatHudActionButtonControl",
)


def _boolish(v: int | None) -> bool | None:
    if v is None:
        return None
    if v in (0, 1):
        return bool(v)
    return None


def _ptr_ok(p: int | None) -> bool:

    return bool(p and p >= 0x1_0000_0000)


@dataclass
class HudActionButtonSnap:
    address: int
    kind: str = "BasicHudActionButtonControl"
    control_key_id: int | None = None
    base_visible: bool | None = None
    button_addr: int | None = None
    interactable: bool | None = None
    enabled: bool | None = None
    rect: HitRect | None = None
    rect_source: str | None = None
    notes: list[str] = field(default_factory=list)
    plausible: bool = True

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "kind": self.kind,
            "address": hex(self.address),
            "control_key_id": self.control_key_id,
            "base_visible": self.base_visible,
            "button": hex(self.button_addr) if self.button_addr else None,
            "interactable": self.interactable,
            "enabled": self.enabled,
            "rect_source": self.rect_source,
            "plausible": self.plausible,
            "notes": self.notes,
        }
        d["rect"] = _rect_dict(self.rect)
        return d


@dataclass
class HudActionFrame:
    pid: int
    gameassembly: int
    client_w: int
    client_h: int
    age_ms: float
    ui_components: list[dict[str, Any]] = field(default_factory=list)
    buttons: list[HudActionButtonSnap] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pid": self.pid,
            "gameassembly": hex(self.gameassembly),
            "client_w": self.client_w,
            "client_h": self.client_h,
            "age_ms": round(self.age_ms, 1),
            "ui_components": self.ui_components,
            "buttons": [b.to_dict() for b in self.buttons],
            "button_count": len(self.buttons),
            "with_rect": sum(1 for b in self.buttons if b.rect is not None),
            "errors": self.errors,
        }


class Il2CppHudActionReader(ProcessReader):
    def __init__(
        self,
        *,
        priority_path: Path | None = None,
        button_hits_path: Path | None = None,
        max_ui: int = 24,
        max_buttons: int = 128,
    ) -> None:
        self._priority = load_priority(priority_path or default_priority_path())
        self._btn_cfg = load_button_hits_config(
            button_hits_path or button_hits_config_path()
        )
        self._max_ui = max_ui
        self._max_buttons = max_buttons
        super().__init__()

    def _klass(self, name: str):
        assert self._h and self._ga
        rva = self._priority.get(name)
        if not rva:

            return None, f"{name}:no_rva"
        klass = resolve_klass(self._h, self._ga, int(rva))
        if not klass:
            return None, f"{name}:no_klass"
        return klass, None

    def capture(
        self,
        *,
        client_w: int = 1920,
        client_h: int = 1440,
        need_rect: bool = True,
        max_wall_s: float | None = None,
        stop_on_strong: bool = False,
    ) -> HudActionFrame | None:
        """读一帧 HudAction。

        need_rect=False：只读可见/可点，跳过 Graphic→rect（状态栏 lean 用，显著加速）。
        stop_on_strong：已找到强停止候选（可见层或 vis+可点/rect）即停，供采证早停。
        max_wall_s：墙钟上限，超时带回已扫到的部分帧。
        """
        t0 = time.perf_counter()
        if not self._ensure():
            return None
        if stop_on_strong and not need_rect:
            return self._capture_current(client_w, client_h,
                (max_wall_s if max_wall_s is not None else .6)-(time.perf_counter()-t0))
        assert self._pid and self._h and self._ga
        frame = HudActionFrame(
            pid=self._pid,
            gameassembly=self._ga,
            client_w=client_w,
            client_h=client_h,
            age_ms=0.0,
        )
        offs = self._btn_cfg["offsets"]
        native_offs = [
            parse_int(x) if not isinstance(x, int) else x
            for x in (self._btn_cfg.get("native_rect_probe_offsets") or [0xB8])
        ]
        if 0xB8 not in native_offs:
            native_offs = [0xB8, *native_offs]

        def _remain_wall() -> float | None:
            if max_wall_s is None:
                return None
            left = float(max_wall_s) - (time.perf_counter() - t0)
            return max(0.05, left)

        def _over_wall() -> bool:
            if max_wall_s is None:
                return False
            return (time.perf_counter() - t0) >= float(max_wall_s)

        strong = False

        klass, err = self._klass("HudActionUIComponent")
        if err:
            frame.errors.append(err)
        elif klass:
            for addr in scan_klass_objects(
                self._h,
                klass,
                max_hits=self._max_ui,
                max_wall_s=_remain_wall(),
                should_stop=_over_wall,
            ):
                if _over_wall():
                    frame.errors.append("wall_timeout_ui")
                    break
                vis = _boolish(read_u8(self._h, addr + OFF_HA_UI_IS_VISIBLE))
                tw = _boolish(read_u8(self._h, addr + OFF_HA_UI_IS_TWEENING))
                need = _boolish(read_u8(self._h, addr + OFF_HA_UI_NEED_UPDATE))
                if vis is None and tw is None and need is None:
                    continue
                cool = None
                try:
                    from mm_assist.memory.process import read_floats

                    fs = read_floats(self._h, addr + OFF_HA_UI_COOLDOWN, 1)
                    if fs and abs(float(fs[0])) < 1e6:
                        cool = float(fs[0])
                except Exception:
                    cool = None
                frame.ui_components.append(
                    {
                        "address": hex(addr),
                        "IsVisible": vis,
                        "IsTweening": tw,
                        "IsNeedUpdate": need,
                        "cooldownRemaining": cool,
                    }
                )


        for kind in BUTTON_CONTROL_KINDS:
            if _over_wall():
                frame.errors.append("wall_timeout_buttons")
                break
            if stop_on_strong and strong:
                break
            klass, err = self._klass(kind)
            if err:
                frame.errors.append(err)
                continue
            if not klass:
                continue
            for addr in scan_klass_objects(
                self._h,
                klass,
                max_hits=self._max_buttons,
                max_wall_s=_remain_wall(),
                should_stop=_over_wall,
            ):
                if _over_wall():
                    frame.errors.append("wall_timeout_buttons")
                    break
                snap = HudActionButtonSnap(address=addr, kind=kind)
                key = read_u32(self._h, addr + OFF_BASIC_CONTROL_KEY_ID)

                if key is not None and 0 <= int(key) < 1_000_000:
                    snap.control_key_id = int(key)
                else:
                    snap.control_key_id = None
                    snap.notes.append(f"key_raw={key}")
                base = read_ptr(self._h, addr + OFF_BASIC_BASE_CONTROL)
                if not _ptr_ok(base):
                    snap.notes.append("no_baseControl")
                    snap.plausible = False
                    frame.buttons.append(snap)
                    continue
                snap.base_visible = _boolish(read_u8(self._h, base + OFF_BASE_IS_VISIBLE))
                btn = read_ptr(self._h, base + OFF_BASE_BUTTON)
                snap.button_addr = btn if _ptr_ok(btn) else None
                if not snap.button_addr:
                    snap.notes.append("no_Button")
                    snap.plausible = bool(snap.base_visible is not None)
                    frame.buttons.append(snap)
                    continue
                snap.interactable = _boolish(
                    read_u8(self._h, btn + offs["ButtonControl.interactable"])
                )
                snap.enabled = _boolish(read_u8(self._h, btn + offs["ButtonControl.enabled"]))
                if need_rect:
                    graphic, gnotes = _resolve_graphic_from_button(self._h, btn, offs)
                    snap.notes.extend(gnotes)
                    if graphic and _ptr_ok(graphic):
                        rect, src, _rt, _nat = _rect_from_graphic(
                            self._h,
                            graphic,
                            offs,
                            cw=float(client_w),
                            ch=float(client_h),
                            native_offsets=native_offs,
                        )
                        snap.rect = rect
                        snap.rect_source = src
                snap.plausible = (
                    snap.base_visible is not None
                    or snap.rect is not None
                    or snap.enabled is not None
                )
                frame.buttons.append(snap)

                if snap.base_visible is True and (
                    snap.interactable is True or snap.rect is not None
                ):
                    strong = True
                    if stop_on_strong:
                        break


        good = [b for b in frame.buttons if b.plausible]
        if good:
            frame.buttons = good

        frame.age_ms = (time.perf_counter() - t0) * 1000
        return frame

    def read_stop_state(self, *, client_w=1920, client_h=1440, max_wall_s=.6, diagnostics=None):
        from mm_assist.memory.il2cpp import ui_memory_read_slot
        from mm_assist.memory.process import MemorySnapshot,find_game_pid,read_identity
        from mm_assist.memory.readers.living_skill_ui import _Objects
        from mm_assist.memory.readers.scene import load_config
        from mm_assist.memory.readers.system_containers import current_entity_components

        def reject(reason):
            if diagnostics is not None:diagnostics['error']=reason
            return None
        deadline=time.perf_counter()+max_wall_s
        with ui_memory_read_slot(timeout_s=min(.25,max(0,max_wall_s))) as acquired:
            if not acquired:return reject('reader_busy')
            if time.perf_counter()>=deadline:return reject('budget')
            if not self._ensure():return reject(self.last_error or 'attach')
            try:
                identity=read_identity(self._h,self._pid)
                if not identity.get('verified') or identity.get('build_id') not in self._btn_cfg['world_geometry_builds']:return reject('unsupported_identity')
                snapshot=MemorySnapshot(self._h,deadline=deadline);o=_Objects(snapshot)
                key=(self._pid,self._ga,identity['birth']);cached=getattr(self,'_stop_metadata',None)
                components,metadata=current_entity_components(snapshot,self._ga,load_config()['typeinfo_rva']['FrameworkSingleton'],
                    {'HudActionComponent','HudActionUIComponent','MainButtonStateComponent'},
                    metadata=cached[1] if cached and cached[0]==key else None)
                action,=components['HudActionComponent'];hud,=components['HudActionUIComponent'];core,=components['MainButtonStateComponent']
                state=o.integer(o.field(core,'<MainButtonState>k__BackingField'))
                last=o.integer(o.field(action,'lastMainButtonState'))
                if diagnostics is not None:diagnostics.update(state=state,last_state=last)
                if not 0<=state<=8 or state!=last:return reject('state_mismatch')
                scope=o.link(hud,'uiResourceScope','UIResourceScope')
                if o.flag(o.field(scope,'isDestroyed')) or o.flag(o.field(hud,'isTweening')) or o.flag(o.field(hud,'isNeedUpdate')):return reject('ui_unready')
                ui=o.link(hud,'ui','HudActionUI');controller=o.link(hud,'uiController','HudActionUIController')
                if o.link(controller,'resourceScope')!=scope:return reject('scope_binding')
                models=o.link(controller,'mainSlotButtons','List`1');data=o.link(controller,'uiDataCache','HudActionUIData')
                if o.link(data,'MainSlotButtons')!=models or not 0<=o.integer(o.field(models,'_size'))<=16:return reject('model_binding')
                if state==1:
                    remaining=deadline-time.perf_counter()
                    if remaining<=0:return reject('budget')
                    frame=self._read_current_geometry(snapshot,o,hud,state,client_w,client_h,deadline-max_wall_s)
                    if frame is None or frame.pid!=self._pid or not any(c.get('address')==hex(hud) for c in frame.ui_components):return reject('positive_geometry')
                if not snapshot.validate() or read_identity(self._h,self._pid)!=identity or find_game_pid()!=self._pid:return reject('snapshot_or_identity')
                self._stop_metadata=(key,metadata)
                return {'stop_visible':state==1,'state':state,'ui':ui,'game_pid':self._pid,'process_identity':identity}
            except (OSError,ValueError,KeyError,TypeError,struct.error) as exc:return reject(str(exc))

    def _capture_current(self, width, height, budget):
        from mm_assist.memory.process import MemorySnapshot, find_game_pid, read_identity
        from mm_assist.memory.readers.living_skill_ui import _Objects
        from mm_assist.memory.readers.scene import load_config
        from mm_assist.memory.readers.system_containers import current_components
        began = time.perf_counter()
        try:
            identity = read_identity(self._h, self._pid)
            if identity.get('build_id') not in self._btn_cfg['world_geometry_builds']:
                return None
            snapshot = MemorySnapshot(self._h, deadline=began+budget)
            key = (self._pid, self._ga, identity['birth'])
            cached = self._current_fields if getattr(self, '_current_field_identity', None) == key else None
            _, components, metadata = current_components(snapshot, self._ga,
                parse_int(load_config()['typeinfo_rva']['FrameworkSingleton']),
                {'HudActionComponent', 'HudActionUIComponent'}, metadata=cached)
            o = _Objects(snapshot)
            state = o.integer(o.field(components['HudActionComponent'], 'lastMainButtonState'))
            if state != 1:
                return None
            frame = self._read_current_geometry(snapshot, o, components['HudActionUIComponent'], state, width, height, began)
            if not snapshot.validate() or read_identity(self._h, self._pid) != identity or find_game_pid() != self._pid:
                return None
            self._current_fields = metadata
            self._current_field_identity = key
            return frame
        except (OSError, ValueError, KeyError, TypeError, struct.error):
            return None

    def _read_current_geometry(self, snapshot, o, hud, state, width, height, began):
        from mm_assist.memory.readers.button_hits import overlay_rect
        scope = o.link(hud, 'uiResourceScope', 'UIResourceScope')
        if o.flag(o.field(scope, 'isDestroyed')):raise ValueError('destroyed HUD')
        if o.flag(o.field(hud, 'isTweening')) or o.flag(o.field(hud, 'isNeedUpdate')):
            raise ValueError('HUD updating')
        ui = o.link(hud, 'ui', 'HudActionUI')
        controller = o.link(hud, 'uiController', 'HudActionUIController')
        if o.link(controller, 'resourceScope') != scope:raise ValueError('HUD scope binding')
        models = o.link(controller, 'mainSlotButtons', 'List`1')
        array = o.link(models, '_items')
        if o.integer(o.field(models, '_size')) != 1 or o.integer(array+0x18) < 1:
            raise ValueError('main model count')
        data = o.typed(o.ptr(array+0x20), 'BasicHudActionButtonData')
        group = o.link(ui, 'buttonSlotGroupControl', 'HudActionButtonSlotGroupControl')
        slot = o.link(group, 'mainSlotControl', 'HudActionButtonSlotControl')
        current = o.link(slot, 'showButtonControl', 'BasicHudActionButtonControl')
        if (o.integer(o.field(current, '<HudActionSheetId>k__BackingField'))
                != o.integer(o.field(data, '<HudActionSheetId>k__BackingField'))):
            raise ValueError('main model binding')
        base = o.link(current, 'baseControl', 'BaseHudActionButtonControl')
        if o.link(base, 'owner') != current or o.link(base, '<CurrentSlot>k__BackingField') != slot:
            raise ValueError('main slot binding')
        button = o.link(base, '<Button>k__BackingField', 'ButtonControl')
        raw = o.typed(o.ptr(o.link(button, 'uiSlot', 'UISlot`1')+0x28), 'ButtonSlot')
        graphic = o.link(raw, 'RaycastTarget', 'NonDrawingGraphic')
        if o.ptr(o.link(button, '<RaycastTarget>k__BackingField')+0x28) != graphic:
            raise ValueError('main ray binding')
        off = self._btn_cfg['offsets']
        if (not o.flag(o.ptr(graphic+0x10)+off['NativeBehaviour.active'])
                or not o.flag(graphic+off['Graphic.m_RaycastTarget'])):
            raise ValueError('inactive main graphic')
        transform = o.typed(o.ptr(graphic+off['Graphic.m_RectTransform'])
            or o.ptr(graphic+off['UIBehaviour.rectTransformCached']), 'RectTransform')
        canvas = o.typed(o.ptr(graphic+off['Graphic.m_Canvas']), 'Canvas')
        rect = overlay_rect(snapshot, transform, canvas, width, height)
        visible = o.flag(o.field(base, '<IsVisible>k__BackingField'))
        enabled = o.flag(o.field(button, 'enabled'))
        interactable = o.flag(o.field(button, 'interactable'))
        if rect is None or not visible or not enabled or not interactable:return None
        execute = o.field(button, 'canExecuteNullable')
        if o.flag(execute) and not o.flag(execute+1):return None
        layer = o.flag(o.field(hud, 'isVisible'))
        control_key = o.integer(o.field(current, '<ControlKeyId>k__BackingField'))
        frame = HudActionFrame(self._pid, self._ga, width, height, (time.perf_counter()-began)*1000)
        frame.ui_components.append({'address': hex(hud), 'IsVisible': layer,
                                    'MainButtonState': state, 'source': 'current_component'})
        frame.buttons.append(HudActionButtonSnap(current, control_key_id=control_key,
            base_visible=visible, button_addr=button, enabled=enabled, interactable=interactable,
            rect=HitRect(*rect, space='client'), rect_source='current_component'))
        return frame


__all__ = [
    "HudActionButtonSnap",
    "HudActionFrame",
    "Il2CppHudActionReader",
]
