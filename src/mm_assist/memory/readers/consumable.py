"""消耗品背包只读。配置 knowledge/ui/config/il2cpp_consumable.json。"""

from __future__ import annotations

import json
import struct
import time
from typing import Any

from mm_assist.knowledge_paths import ui_config
from mm_assist.memory.il2cpp import (
    module_base,
    parse_int,
    read_il2cpp_string,
    read_unique_string,
    resolve_klass,
    scan_klass_objects,
)
from mm_assist.memory.process import MemorySnapshot, read_mem, read_ptr, read_signed
from mm_assist.memory.readers.mm_dict import iter_ptr_values
from mm_assist.memory.readers.system_containers import read_sc_component
from mm_assist.memory.component_hints import load_hint, save_hint
from mm_assist.memory.evidence import root_observation


def _cfg() -> dict[str, Any]:
    return json.loads(ui_config("il2cpp_consumable.json").read_text(encoding="utf-8"))


def _i64(hproc, addr: int) -> int | None:
    return read_signed(hproc, addr, 8, read_mem)


def _plausible_name(name: str) -> bool:
    if not name or len(name) > 64:
        return False
    return any("\u4e00" <= ch <= "\u9fff" for ch in name)


def _read_unique(hproc, obj: int, field_off: int) -> str:
    return read_unique_string(hproc,obj,field_off,64,read_ptr,read_il2cpp_string)


def _decode_bag(hproc, comp: int, off: dict[str, int], stack_klass: int | None) -> dict[str, int]:
    stacks = read_ptr(hproc, comp + off["ConsumableInventoryComponent.ConsumableStacks"])
    if not stacks:
        return {}
    dict_offs = {
        "count": off["MMDictionary.count"],
        "values": off["MMDictionary.values"],
        "arr_max": 0x18,
        "arr_vec": 0x20,
    }
    bag: dict[str, int] = {}
    for stk in iter_ptr_values(hproc, stacks, dict_offs):
        if stack_klass and read_ptr(hproc, stk) != stack_klass:
            continue
        sheet = read_ptr(hproc, stk + off["ConsumableStack.SheetData"])
        cnt = _i64(hproc, stk + off["ConsumableStack.Count"])
        if not sheet or cnt is None or cnt <= 0 or cnt > 10**12:
            continue
        name = _read_unique(hproc, sheet, off["ConsumableSheetData.DisplayName"])
        if not _plausible_name(name):
            continue
        bag[name] = bag.get(name, 0) + int(cnt)
    return bag


_BAG_PID = 0
_BAG_COMP = 0


def reset_bag_cache_for_tests() -> None:
    global _BAG_PID, _BAG_COMP
    _BAG_PID = 0
    _BAG_COMP = 0


def _try_bag(
    hproc, comp: int, klass: int, off: dict[str, int], stack_klass: int | None
) -> dict[str, int]:
    if not comp or read_ptr(hproc, comp) != klass:
        return {}
    with root_observation('items', hproc, comp, (0, off['ConsumableInventoryComponent.ConsumableStacks']), accepted=False) as root:
        result = _decode_bag(hproc, comp, off, stack_klass)
        root.accepted = bool(result)
        return result


def read_consumable_counts(hproc, pid: int, *, allow_scan: bool = True) -> dict[str, int] | None:
    cfg = _cfg()
    ga = module_base(pid, str(cfg.get("module") or "GameAssembly.dll"))
    if not ga:
        return None
    rva = parse_int(cfg["typeinfo_rva"]["ConsumableInventoryComponent"])
    klass = resolve_klass(hproc, ga, rva)
    if not klass:
        return None
    off = {k: parse_int(v) for k, v in cfg["offsets"].items()}
    stack_rva = parse_int(cfg["typeinfo_rva"].get("ConsumableStack") or 0)
    stack_klass = resolve_klass(hproc, ga, stack_rva) if stack_rva else None
    sc_rva = parse_int(cfg["typeinfo_rva"].get("SystemContainers") or 0)
    global _BAG_PID, _BAG_COMP
    if _BAG_PID != int(pid) or not _BAG_COMP:
        _BAG_PID = int(pid)
        _BAG_COMP = load_hint(hproc, pid, "bag", klass)
    if _BAG_PID == int(pid) and _BAG_COMP:
        cached = _try_bag(hproc, _BAG_COMP, klass, off, stack_klass)
        if cached:
            return cached
        _BAG_COMP = 0
    sc_comp = (
        read_sc_component(
            hproc,
            ga,
            sc_rva,
            off["SystemContainers.ConsumableInventoryComponent"],
            klass,
        )
        if sc_rva
        else None
    )
    if sc_comp:
        bag = _try_bag(hproc, sc_comp, klass, off, stack_klass)
        if bag:
            _BAG_PID = int(pid)
            _BAG_COMP = int(sc_comp)
            save_hint(pid, "bag", _BAG_COMP)
            return bag
    if not allow_scan:
        return None
    best: dict[str, int] = {}
    best_comp = 0

    def _real_bag(_name: str, addr: int) -> bool:
        nonlocal best, best_comp
        bag = _try_bag(hproc, addr, klass, off, stack_klass)
        if not bag:
            return False
        if len(bag) > len(best):
            best = bag
            best_comp = int(addr)
        return True

    scan_klass_objects(
        hproc,
        klass,
        max_hits=4,
        max_wall_s=20.0,
        hit_filter=_real_bag,
    )
    if not best:
        return None
    _BAG_PID = int(pid)
    _BAG_COMP = best_comp
    save_hint(pid, "bag", _BAG_COMP)
    return best


def read_storage_counts(hproc, pid: int) -> dict[str, dict[str, int]] | None:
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
        fields = {key: off['ConsumableInventoryComponent.ConsumableStacksIn' + kind + 'Storage']
                  for key, kind in [('account', 'Account'), ('character', 'Character')]}
        bag_offset = off['ConsumableInventoryComponent.ConsumableStacks']
        with root_observation('storage', hproc, comp, (0, bag_offset, *fields.values()), accepted=False) as root:
            result = {}
            dictionaries = {o.typed(o.ptr(comp + bag_offset), 'MMDictionary`2')}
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
