from __future__ import annotations

import json
import struct
import time
from dataclasses import dataclass, field

from mm_assist.knowledge_paths import ui_config
from mm_assist.memory.il2cpp import module_base, parse_int, ui_memory_read_slot
from mm_assist.memory.process import (
    MemorySnapshot, close_handle, find_game_pid, open_process,
    process_handle_alive, read_identity,
)
from mm_assist.memory.readers.living_skill_ui import _Objects


PHASE_LABELS = {
    'waiting_process': '游戏已退出，等待新进程',
    'title': '标题页面',
    'character_select': '角色选择',
    'in_game': '进入游戏',
    'loading': '页面切换中',
    'unknown': '页面未就绪',
}


@dataclass
class GamePhase:
    phase: str = 'unknown'
    identity: dict = field(default_factory=dict)
    error: str = ''
    root: int = 0

    @property
    def token(self):
        return self.identity.get('pid'), self.identity.get('birth'), self.phase


def read_current_phase(snapshot, ga, presentation_rva):
    o = _Objects(snapshot)
    klass = o.ptr(ga+presentation_rva)
    if klass < 0x100000000:
        raise ValueError('presentation_not_ready')
    root = o.typed(o.ptr(o.ptr(klass+0xb8)), 'PresentationSingleton')
    if o.ptr(root) != klass:
        raise ValueError('presentation_binding')
    service = o.link(root, '<UIInstanceService>k__BackingField', 'UIInstanceService')
    table = o.link(service, 'handleTable', 'UIInstanceHandleTable')
    handles = o.dictionary(o.link(table, 'handleTable'), integer_keys=True, max_entries=1024)
    current = {}
    changing = False
    for _, handle in handles:
        o.typed(handle, 'UIInstanceHandle')
        status = o.integer(o.field(handle, '<Status>k__BackingField'))
        if status not in range(5):
            raise ValueError('instance_status')
        instance = o.link(handle, '<Instance>k__BackingField')
        if not instance:
            if status == 2:
                raise ValueError('active_instance_missing')
            continue
        name = o.name(instance)
        if name not in ('TitleUIInstance', 'HudUIInstance'):
            continue
        if status != 2:
            changing = changing or status in (1, 3)
            continue
        if name in current:
            raise ValueError('duplicate_phase_instance')
        current[name] = instance
    if len(current) > 1:
        raise ValueError('phase_conflict')
    if 'TitleUIInstance' in current:
        component = o.link(current['TitleUIInstance'], 'characterSelectionUIComponent',
                           'CharacterSelectionUIComponent')
        phase = 'character_select' if o.flag(o.field(component, 'isActive')) else 'title'
    elif 'HudUIInstance' in current and not changing:
        phase = 'in_game'
    else:
        phase = 'loading'
    if not snapshot.validate():
        raise ValueError('phase_changed')
    return phase, root


class GamePhaseReader:
    def __init__(self):
        self._h = None
        self._pid = None
        self._ga = None

    def close(self):
        if self._h is not None:
            close_handle(self._h)
        self._h = self._pid = self._ga = None

    def read(self, hwnd=None):
        identity = {}
        try:
            pid = find_game_pid(hwnd=hwnd) if hwnd != 0 else None
            if not pid:
                self.close()
                return GamePhase('waiting_process')
            if self._pid != pid or not process_handle_alive(self._h):
                self.close()
                self._h = open_process(pid)
                self._pid = pid
                self._ga = module_base(pid, 'GameAssembly.dll')
            identity = read_identity(self._h, pid)
            if not identity.get('verified'):
                return GamePhase(identity=identity, error=identity.get('reason', 'client_build_unverified'))
            if not self._ga:
                self._ga = module_base(pid, 'GameAssembly.dll')
            if not self._ga:
                return GamePhase('loading', identity, 'gameassembly_not_found')
            cfg = json.loads(ui_config('il2cpp_ui_stack.json').read_text(encoding='utf8'))
            with ui_memory_read_slot(timeout_s=.05) as acquired:
                if not acquired:
                    return GamePhase(identity=identity, error='phase_read_busy')
                snapshot = MemorySnapshot(self._h, deadline=time.perf_counter()+.3)
                phase, root = read_current_phase(snapshot, self._ga,
                    parse_int(cfg['typeinfo_rva']['PresentationSingleton']))
            if (not process_handle_alive(self._h) or find_game_pid(hwnd=hwnd) != pid
                    or read_identity(self._h, pid) != identity):
                self.close()
                return GamePhase(error='process_binding_changed')
            return GamePhase(phase, identity, root=root)
        except (OSError, ValueError, KeyError, TypeError, struct.error) as exc:
            self.close()
            return GamePhase(identity=identity, error=str(exc))
