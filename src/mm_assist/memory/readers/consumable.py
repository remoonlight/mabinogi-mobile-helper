"""当前角色的消耗品背包及仓库只读，字段由登记配置提供。"""
from __future__ import annotations

import json
import struct
import time
from typing import Any

from mm_assist.knowledge_paths import ui_config
from mm_assist.memory.il2cpp import module_base, parse_int
from mm_assist.memory.process import MemorySnapshot, read_mem
from mm_assist.memory.evidence import root_observation


def _cfg() -> dict[str, Any]:
    return json.loads(ui_config("il2cpp_consumable.json").read_text(encoding="utf-8"))


def _plausible_name(name: str) -> bool:
    return bool(name and len(name) <= 64 and any("\u4e00" <= ch <= "\u9fff" for ch in name))


def read_consumable_counts(hproc, pid: int, *, allow_scan: bool = True) -> dict[str, int] | None:
    result = _read_current_counts(hproc, pid, storage=False)
    return result['bag'] if result is not None else None


def read_storage_counts(hproc, pid: int) -> dict[str, dict[str, int]] | None:
    return _read_current_counts(hproc, pid, storage=True)


def _read_current_counts(hproc, pid: int, *, storage: bool) -> dict[str, dict[str, int]] | None:
    from mm_assist.memory.readers.living_skill_ui import _Objects
    from mm_assist.memory.readers.system_containers import current_components
    from mm_assist.memory.readers.ui_tree import default_priority_path, load_priority

    try:
        cfg = _cfg()
        ga = module_base(pid, str(cfg.get('module') or 'GameAssembly.dll'))
        if not ga:
            return None
        off = {k: parse_int(v) for k, v in cfg['offsets'].items()}
        snapshot = MemorySnapshot(hproc, deadline=time.perf_counter() + .5, reader=read_mem)
        o = _Objects(snapshot)
        _, components, _ = current_components(snapshot, ga,
            load_priority(default_priority_path())['FrameworkSingleton'], ('ConsumableInventoryComponent',))
        comp = components['ConsumableInventoryComponent']
        bag_offset = off['ConsumableInventoryComponent.ConsumableStacks']
        fields = ({key: off['ConsumableInventoryComponent.ConsumableStacksIn' + kind + 'Storage']
                   for key, kind in [('account', 'Account'), ('character', 'Character')]}
                  if storage else {'bag': bag_offset})
        with root_observation('storage' if storage else 'items', hproc, comp,
                              tuple(dict.fromkeys((0, bag_offset, *fields.values()))), accepted=False) as root:
            result = {}
            dictionaries = {o.typed(o.ptr(comp + bag_offset), 'MMDictionary`2')} if storage else set()
            seen = set()
            for key, offset in fields.items():
                bag = o.typed(o.ptr(comp + offset), 'MMDictionary`2')
                if bag in dictionaries:
                    return None
                dictionaries.add(bag)
                count = o.integer(bag + off['MMDictionary.count'])
                if not 0 <= count <= 4096:
                    return None
                stock = {}
                if count:
                    values = o.ptr(bag + off['MMDictionary.values'])
                    if not values or not count <= o.integer(values + 0x18) <= 8192:
                        return None
                    for i in range(count):
                        stack = o.ptr(values + 0x20 + i * 8)
                        if not stack:
                            continue
                        if stack in seen:
                            return None
                        seen.add(stack)
                        o.typed(stack, 'ConsumableStack')
                        sheet = o.typed(o.ptr(stack + off['ConsumableStack.SheetData']), 'ConsumableSheetData')
                        name = o.text(o.ptr(sheet + off['ConsumableSheetData.DisplayName']))
                        amount = struct.unpack('<q', o.raw(stack + off['ConsumableStack.Count'], 8))[0]
                        if not _plausible_name(name) or not 0 < amount <= 10**12:
                            return None
                        stock[name] = stock.get(name, 0) + amount
                result[key] = stock
            if not snapshot.validate():
                return None
            root.accepted = True
            return result
    except (OSError, ValueError, KeyError, TypeError, struct.error):
        return None
