# 历史 TypeInfo RVA 缺口 · 2026-09-10

[结构化完整对照](il2cpp_rva_gap_20260910.json)保留147行、13组歧义全名及7个未重核方法；[回归](../../../tests/test_historical_rva_evidence.py)校验每行状态、汇总及歧义完整性。该记录不登记当前偏移。

**LIVE（2026-09-10）**：重 dump 对拍后已改材料与装备读取偏移：`ConsumableStack.Count` 从 `0xA8` 改为 `0xB0`；`SystemContainers` 中材料背包为 `+0x2A08`、工具背包为 `+0x2C70`、装备槽为 `+0x2C60`。读取先在通过 klass 校验的 `SystemContainers` 实例中取值，找不到才回退堆扫。LIVE 读到约 180 条材料（如染色劑 75）和 10 件已装备工具（如精巧鶴嘴鋤 30/30），材料背包与工具耐久读数**用户已确认可用**。加工槽看起来可读，但本刀未改 `facility`。未点 10h。

## dump 备注

- 游戏：`GameAssembly.dll` 302,561,272 B，LastWrite 2026-09-09；UnityPlayer **2021.3.51p3**；metadata **31**。
- 官方 Perfare **v6.7.46** PlusSearch 命中 `CodeRegistration=18CCBE850` 后 `OverflowException`（已知 2021.3.5x + v31 问题）。
- 实际成功：Nightshades1/Il2CppDumper v1.0（Perfare 系 fork），`ForceIl2CppVersion=29` + `DisablePlusSearch=true`；`CodeRegistration=18CCBE860` `MetadataRegistration=18F577EF0`。
- 产物：`_ref/il2cpp_dump/script.json` 约 711MB；`dump.cs` 约 194MB；`il2cpp.h` 约 311MB。Address 按 Dumper 惯例当 **RVA**。
- `script.json` 的 TypeInfo `Name` 带命名空间，匹配用短类名后缀；冲突列出全部候选。


当前客户端与配置以 [支持表](../config/il2cpp_client_builds.json) 为准。
