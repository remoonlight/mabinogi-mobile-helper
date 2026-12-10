# IL2CPP / 客户端解析总览（项目用）

> 当前入口（2026-10-01核对）：[内存能力矩阵](il2cpp_mem_verified.md)与[生活备料效率验证](reports/life_memory_efficiency.md)。本篇下方为2026-08-21架构/偏移历史，含已迁移或本仓缺失的旧模块、探针和命令。地区名当前已有GameSpace读取，停止态当前优先HudAction；实际源码和配置优先于下方旧描述。

> 更新：2026-08-21（入口链到已验可用总表）  
> 当时的只读感知与R-bgclick笔记仅作历史来源；当前输入范围见 [TESTING](../../docs/TESTING.md)。
> **已验证可用方法总表**（A/B/C 档）：[il2cpp_mem_verified.md](il2cpp_mem_verified.md)  
> 本地偏移来源：`_ref/il2cpp_dump/` 保留历史完整 dump，`layout_exports/` 按客户端 ID 保存 2026-11-04、2026-11-18 和 2026-11-25 的字段导出。2026-09-30 的 TypeInfo 与字段布局依据见 `logs/converge_20260930/client_version/dump/` 中的 `script.json` 与 `il2cpp.h`。版本登记和运行核对见[支持表](config/il2cpp_client_builds.json)与[运行命令](../../docs/RUNTIME.md#内存版本与字段核对)。
> 坐标专页：`il2cpp_position.md`（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） · 配置：[il2cpp_position.json](config/il2cpp_position.json)
> 输入 Hook：`il2cpp_input_hook.md`（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） · [il2cpp_input_hook.json](config/il2cpp_input_hook.json)

---

## 1. 客户端事实

| 项 | 值 |
|----|-----|
| 游戏 | 台服《瑪奇 Mobile》官方 PC |
| 进程 | `MabinogiMobile.exe` |
| 安装数据 | `D:\MabinogiMobile_TW\appdata\` |
| IL2CPP 模块 | `GameAssembly.dll` |
| Metadata | `MabinogiMobile_Data\il2cpp_data\Metadata\global-metadata.dat` |
| 引擎痕迹 | `UnityPlayer.dll` · `MabinogiMobile_Data` |
| Dump 工具 | `tools/Il2CppDumper/`（需 `DOTNET_ROLL_FORWARD=Major`） |
| 版本 | Metadata / IL2CPP **31**（Dumper 按 29 解析成功） |
| `script.json` Address | **RVA**（相对 `GameAssembly` 基址） |

重 dump 命令备忘：

```text
set DOTNET_ROLL_FORWARD=Major
tools\Il2CppDumper\Il2CppDumper.exe ^
  D:\MabinogiMobile_TW\appdata\GameAssembly.dll ^
  D:\MabinogiMobile_TW\appdata\MabinogiMobile_Data\il2cpp_data\Metadata\global-metadata.dat ^
  _ref\il2cpp_dump
```

（控制台重定向时末尾 `Console.ReadKey` 可能报错，**只要输出文件已写出即可**。）

---

## 2. 架构要点（读坐标/状态时）

- 逻辑侧是 **ECS 风格组件容器**，不是简单的 `LocalPlayer` 单例。
- 总入口类型：`Client.CodeGenerated.SystemContainers`（实现 `IGameLogicSystem` / `IPresentationSystem`）。
- **无** `SystemContainers.Instance` 静态字段 → 实例靠 TypeInfo→klass 堆扫描，或后续找其它根。
- UI / 地图大量依赖 `*Component` + `ControlObjectEntity<T>` picker。

常用 TypeInfo RVA（`script.json`）：

| 类型 | TypeInfo RVA |
|------|----------------|
| `SystemContainers` | `0x79AC6C8` |
| `ControlObjectLocationInaccurateUpTo1mComponent` | `0x7B3EFB8` |
| `Shared.WorldDatas.Location` | `0x7AD0F10` |
| `MapComponent` / `IMapComponent` | `0x7B571C8` / `0x7B08AC8` |
| `CurrentViewingMapUIComponent` | `0x794D9F8` |
| `ChannelIdentifierComponent` | `0x79884C8` |
| `InteriorStateComponent` | `0x79E3470` |
| `ControlObjectIdentityComponent` | `0x7B3E8E8` |
| `EquipmentToolInventoryComponent` | `0x7963D40` |
| `EquipmentTool` | `0x7962200` |

---

## 3. 已接通：世界坐标（状态面板用）

### 主读链（v2，三源实机一致）

```text
MapComponent.PlayerPosition     TypeInfo 0x7B571C8  +0x10 Vector2
ControlObjectTransform.Pos3D    TypeInfo 0x7B42D08  +0x10 → 取 X,Z（Y=高度）
ControlObjectLocationInaccurate TypeInfo 0x7B3EFB8  +0x10（±1m，仅回退）
```

| 项 | 值 |
|----|-----|
| 主源 | `MapComponent`（与 Transform XZ 同值） |
| 首次解析 | 约 10–20s（堆扫） |
| 后续读 | 约数 ms |
| 探测 | `历史探针il2cpp_position_probe（本仓已移除）` |

### 界面 / 地理内存（部分）

| 可读 | 不可直接读 |
|------|------------|
| 地图是否打开、小地图可见、背包/对话开关（需防误报） | **地名中文**（杜巴頓等） |
| `MapType`：大陆/城镇/地下城/月亮门 | SheetId→中文需表 |
| `ChannelSheetId` 数值 | |

实现：`il2cpp_scene.py` + `il2cpp_scene.json`；状态栏 OCR 与内存合并，地名仍靠 OCR。

### 结构偏移

| 结构/字段 | 偏移 |
|-----------|------|
| `Location.Position` (`Vector2`) | `+0x0` |
| `Location.Direction`（4B） | `+0x8` |
| 组件 `location` | `+0x10` |
| 组件 `hasControlObject` | `+0x1C` |
| `SystemContainers` → 该组件指针 | `+0x2930` |

### 勿当自己坐标

`RelativeLocationComponent`（SC `+0x2FA0`）= Stella 拾取点字典，**不是**角色位置。

---

## 4. 项目相关、尚未接线（按优先级）

### P0 — 已穿戴 Tip / 工具耐久（内存，已接线底座）

配置：[il2cpp_equip.json](config/il2cpp_equip.json) · 实现：`il2cpp_equip.py` · 探针：`历史探针il2cpp_equip_probe（本仓已移除）` · **状态栏读法汇总**：[equip_durability_mem.md](equip_durability_mem.md)

| 类型 | SC 偏移 / 字段 | 说明 |
|------|----------------|------|
| `EquipmentSlotComponent` | SC `+0x2B00` → `equipmentSlots@0x10` | 已穿戴战斗槽（MainHand=101 等） |
| `EquipmentToolInventoryComponent` | SC `+0x2B10` → `equipmentToolSlots@0x28` | 已装备生活工具 |
| `Equipment` | TypeInfo `0x792AFF0` | `Durability@0x20` · 主属性 `@0x4C/0x50` · `AdditionalAttackPower@0x58` · `sheetData@0x190` |
| `EquipmentTool` | TypeInfo `0x7962200` | `Durability@0x20` · `Basic/BaseAttribute@0x4C/0x50` · `sheetData@0xB0` |
| `EquipmentSheetData` / `EquipmentToolSheetData` | DisplayName=`UniqueString` | 中文名走 `actualString`→`System.String` |
| `SystemContainers` | dump 记 `+0x2B00/+0x2B10` | 实机堆扫常见假阳性；**主路径改为组件 TypeInfo 堆扫+字典打分** |

已接：满值差、刻印/镶孔、效果 `{0}`（Action→Const/Rune/Jewel 参数）。未接：背包全量、OCR tip ROI、接到 `life_level_loop` / `tool_repair`。

### P1 — 更准坐标 / 朝向

| 类型 | 要点 |
|------|------|
| `MapComponent.PlayerPosition` | SC `+0x2DB8` → 组件 `+0x10`；另有 `PlayerDirection@0x18` |
| `IStageObjectLocationComponent.position` | 精确 `Vector2@0x10`（经 ControlObjectEntity） |
| `MinimapControlData.ObserverPosition` | 对象 `+0x30`；script 无 TypeInfo，实例难找 |

### P1 — 地图 UI 态（补 OCR）

| 类型 | 要点 |
|------|------|
| `CurrentViewingMapUIComponent` | `MapType@0x20` · `GeoDataKey@0x24` · 频道 SheetId |
| `MapPosition` | `float X,Y` — 地图层坐标 |
| `MapPositionCalculator` | `WorldPositionToMapPosition` / 逆变换 |
| `MapPositionAndZoomChangeDetectComponent` | `CurrentMapPosition` / `CurrentZoom`（禁滚轮时的视口源） |
| `ChannelIdentifierComponent` | SC `+0x27A0`；`ChannelSheetId@0x10`、是否换频 |
| `InteriorStateComponent` | SC `+0x2CA0`；`IsPlayerIndoor@0x18` |
| `ControlObjectIdentityComponent` | SC `+0x2920`；`characterId` / `name` — 确认「自己」 |

地名字符串多半要 **SheetId→表** 或继续 OCR，内存侧先拿 ID/枚举。

### 像素侧已有（非 IL2CPP）

| 资源 | 用途 |
|------|------|
| `knowledge/ui/minimap_roi.json` | 右上圆小地图 ROI（1920×1440，center≈1791,122 r≈111） |
| `knowledge/ui/statebar_mem_params.md` | 界面态 + 地理 OCR + 状态面板 |
| `knowledge/ui/mem_position.json` | 旧绝对地址回退（重启易失效） |

---

## 当前版本核对入口

旧模块／探针对应表和换包操作已移除。当前客户端与字段核对见 [RUNTIME](../../docs/RUNTIME.md#内存版本与字段核对)，当前函数可用 [AST查询](../../scripts/code_symbols.py)定位。
