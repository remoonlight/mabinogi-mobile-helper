# 工具耐久历史对象链

当前读取在 [equip_tools.py](../../src/mm_assist/memory/readers/equip_tools.py)，门槛与缓存接口在 [tool_repair.py](../../src/mm_assist/tool_repair.py)。下方仅保留2026-08-21对象链与偏移来源；旧StateHud和45秒缓存说明已删，不能按旧描述操作当前版本。

## 2. 内存对象链

```text
GameAssembly.dll
  ├─ EquipmentToolInventoryComponent   (TypeInfo → json)
  │     equipmentToolSlots @ +0x28     → MMDictionary<slotKey, EquipmentTool*>
  │
  └─ EquipmentTool
        Id            @ +0x10
        Durability    @ +0x20          ← 当前耐久（i32）
        sheetData     @ +0xB0          → EquipmentToolSheetData*
              DisplayName   @ +0x18    ← 中文名（UniqueString）
              MaxDurability @ +0x50    ← 上限
```

战斗装（旁路，同一次快照）：

```text
EquipmentSlotComponent
  equipmentSlots @ +0x10  → MMDictionary<slotKey, Equipment*>
Equipment
  Durability @ +0x20
  sheetData  @ +0x190 → MaxDurability @ +0x84
```

槽位枚举（战斗）见 json `equipment_slot_type`（MainHand=101 …）。工具槽 key 随游戏字典，解码时原样保留。

| 配置键 | 典型 RVA / 偏移（以 json 为准） |
|--------|--------------------------------|
| `EquipmentToolInventoryComponent` | TypeInfo `0x7963D40` |
| `EquipmentTool` | TypeInfo `0x7962200` |
| `EquipmentTool.Durability` | `+0x20` |
| `EquipmentToolSheetData.MaxDurability` | `+0x50` |
| SC 字段（备） | `SystemContainers.+0x2B10` → ToolInventory |

**主路径**：组件 TypeInfo **堆扫 + 字典打分**（实机 SC 指针常假）。  
**轮询路径**：`allow_scan=False` 复用已缓存的组件指针，只重读各件 `Durability`（否则栏上会冻住）。

---
