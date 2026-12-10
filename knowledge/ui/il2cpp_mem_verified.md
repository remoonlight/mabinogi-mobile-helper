# IL2CPP 内存只读能力与证据

2026-10-14当前设施属性改按语义名称读取：当前Name.ToString实际跳转至BC4EC00，RIP引用的UniqueStringErinn TypeInfo为1083DA68，类名及静态永久字符串表已实机只读确认；完整20项映射保留在`facility_name_table_readonly_20261014.json`。数字ID随进程变化，旧115868／108151不再作为运行常量。生产按当前表解析名称／类型，以isGetAll与isMoveToFacilityVisible联合控件判断；表／指针／字符串与窗口关联同次复核，预算仍180ms。下方10-13数字schema只作历史依据；当前验证与加载状态见[STATUS](../../docs/STATUS.md)。

2026-10-13加工总览按钮只读：当前UIAPI.Stacking.players→AlteringFacilityPopupUIInstance(type@50,handle@68)→MMMLUIHandle→MMMLService.windows→UnityMMMLWindow.elements。MMMLUITextElement.text@80与raw UIText.text@E0一致，沿Parent取MMMLButtonElement布局（Left,Width,Top,Height），按global_ScreenSize映射game_frame。金屬远程／到站／领取后空槽、木材空槽及关页对照确认身份和控件有效性；空槽保留的全部領取控件仍enabled/interactable/canExecute，不能单独作可领证明。注册完整20属性schema后，以115868可领bool和108151前往可见bool联合控件判定，XValue.True/False确认i32=1/2；这是当前客户端经验登记ID，FacilityUIWriter静态Name未解析，不外推跨版本。源码／配置、证据与验收限制见`logs/life_verify_20261001/facility_memory_20261013_audit.json`。仅方法B只读确认，真实投领到账和长挂未验。

用户继续要求区分歐拉大陸与其他地区、直接判断UI当前选择。方法B杜巴頓／大陆／萊爾特丘陵配对证实：MapType只分World／Town／Dungeon／MoonGate，Town同时用于杜巴頓与萊爾特，单独枚举不能定地区；世界／地区键可跨层残留，UIStateSelector.tweenValue三图均0，均不单独作为选中判据。已接当前地图实例ctx→builder→stage→CurrentViewingMapUIComponent与MapImageUI已加载资源、MapButtonUI原始标题，按类型＋资源＋对应标题细分大陆／杜巴頓，萊爾特保留粗map和selected_title，地图加载／并发切换不沿用旧细分。修复通用map_type=2直接报杜巴頓的旧误判；相关旧断言按实机事实更新，保留玩家地点不得猜图和原图后备。18项新增回归覆盖三份原始JSON、读取→状态→认页／即时导航、加载及并发失效；本轮完整离线**1773 passed／3 skipped／3既有warnings**（296.32秒），`map_tier_20261013_full.txt`。游戏19156／watch21852，新进程加载当前代码只读验三地图，认页模板0／OCR0，关图map_identity／map_view均清空；**离线已过；实机三地图与关图只读已验，脱困／修理业务未测**。无游戏键鼠，未重启watch或恢复旧生活代，原状态栏需重新打开加载新代码；证据与独立指纹见同审计。

## 当前代码入口

```powershell
python scripts/code_symbols.py read_facility_queues take_snapshot Il2CppUiStackReader
```

当前状态见 [STATUS](../../docs/STATUS.md)，下方只保留历史配对与字段来源。

## 2026-10-13 地图当前listener与有效资源

本仓dump：`UIStackingService.listeners@0x20 → MapUIInstance`实现IUIStackingListener；hudUIStepState@0x80、mapShowHideResourceScope@0x88、isComponentCreated@0xF8、isRegisteredAsStackingListener@0xF9；`MapResourceScope.ResourceScope@0x10 → UIResourceScope.isDestroyed@0x20`。只读当前UIAPI静态Stacking，不以堆上残留类名证明开图；MMList version@0x18／size@0x1C，核容量及根／内容／关联双读。

游戏19156／watch21852，用户手动开到杜巴頓：players为空，listeners含DialogUIHider及唯一MapUIInstance；created／registered为1，当前资源destroyed为0。前后采样与PrintWindow客户区原图`map_listener_20261013_opened_1791845492515181600.json/png`；最终生产reader→scene→payload→认页及即时导航`map_production_20261013_opened_final_1791846330636163000.json/png`确认粗map、模板0／OCR0，均在`logs/life_verify_20261001/`。关图残留对照待用户操作。当前watch未重启，原生活代仍暂停；全程零游戏输入。

## 2026-10-12／13 角色四分页只读配对

游戏19156／watch26944，方法B无键鼠：我的資訊0、戰鬥技能1、生活技能大格2、職業3均有同拍原图。开关重建后实例和viewmodel地址都改变，仍正确读到資訊0；日常採集列表反例仍为2，但新增LivingSkillUIInstance与SizeAdjustmentSender，禁止当大格。证据在`logs/life_verify_20261001/profile_memory_20261012_*.json/png`，每份保留原图哈希、源码配置指纹、PID、三次读数及图后复核。

当前链为UIAPI.Stacking→players（MMList version@0x18／size@0x1C）→UIStackingPlayer.instance→NewProfileUIInstance.viewModelComponent@0x68→ProfileUIViewModelComponent.currentTopCategory@0x30；字段来自本仓dump。与NewProfileUIState.TopCategory@0x10只读开窗参数不同。当前实现只替代无其它层的四分页认页；值4、重复实例、关联变化、异常、过期和技能列表／详情保留原判断。

## 2026-09-10及更早历史读数记录

> 更新：2026-09-10  
> 2026-09-10 换包后：状态栏 **地区 / 坐标 / 界面 / stp 用户已确认可用**（A 档 TypeInfo 已改号）。加工槽、材料背包与工具耐久的 TypeInfo 和偏移已对拍；材料背包与工具耐久读数**用户已确认可用**。
> 范围：台服 `MabinogiMobile.exe` / `GameAssembly.dll` **只读堆扫**（禁写玩法数值）  
> 总览：[il2cpp_overview.md](il2cpp_overview.md) · 状态栏参数：[statebar_mem_params.md](statebar_mem_params.md) · 耐久：[equip_durability_mem.md](equip_durability_mem.md)  
> 下方记录来自当时环境，含外部主仓/历史缺失路径；不可按名称推定本仓仍有实现。RVA随客户端变化，当前结论见上方矩阵。

---

## 1. 怎么读本表

| 档 | 含义 |
|----|------|
| **A · 日常可用** | `state-watch` / 投料·练技能主路径在用；栏上或门闩已吃到真读数 |
| **B · 条件可用** | 探针或导出实机通过，通常依赖对应界面打开，或用于历史归档 |
| **C · 旁证 / 诊断** | 能读到，但**不得单独当成败主判**；或明确 `usable_claim=false` |

复验统一：`set PYTHONPATH=src`，游戏进场景（有的还要开指定面板），再跑对应 `*_probe`。

---

## 2. A 档 · 日常可用（主源）

### 2.1 角色水平坐标

| | |
|--|--|
| **读到** | `(x, z)` 地图二维位置，走动会变 |
| **主链** | `MapComponent.PlayerPosition` @ `+0x10`（Vector2） |
| **对齐/回退** | `ControlObjectTransform` 取 XZ；`LocationInaccurate` ±1m |
| **配置 / 代码** | [`il2cpp_position.json`](config/il2cpp_position.json) · `il2cpp_position.py` |
| **探针** | `历史探针il2cpp_position_probe（本仓已移除）` |
| **证据** | `RESULT_coord_ok_2026-07-30`（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)）（用户确认栏上可用） |
| **用法** | `state-watch`：`allow_scan=False` 冷启动后台重绑；禁「离原点最近」 |

### 2.2 地区中文名 + 频道旁证

| | |
|--|--|
| **读到** | `GameSpace.DisplayName`（权威地区文案）；`ChannelSheetId`；地下城/换频标志 |
| **主链** | `ChannelIdentifier` → `GameSpaceAPI.CurrentGameSpaceSheetData` → `DisplayName` |
| **配置 / 代码** | [`il2cpp_scene.json`](config/il2cpp_scene.json) · `il2cpp_scene.py` |
| **探针** | `历史探针il2cpp_scene_probe（本仓已移除）` |
| **证据** | [statebar_mem_params.md](statebar_mem_params.md)「地区 · 可用」；换图会变 |
| **用法** | `resolve_geo_name`：非空 DisplayName 优先；`channel_regions` 仅兜底 |

### 2.3 界面粗参 inv / menu / dlg

| | |
|--|--|
| **读到** | 背包开否、是否离开主界面、对话是否开着（上栏 `0/1/?`） |
| **主链** | `InventoryVisible`；`HudUIVisible`（HideAll / HudUIStep=12 对话）；menu 叠亮规则见下 |
| **配置 / 代码** | 同上 `il2cpp_scene` · 读法详解 [statebar_mem_params.md §5](statebar_mem_params.md) |
| **探针** | `il2cpp_scene_probe --watch` |
| **冻结要点** | dlg 认 **HudUIStep==12**（DialoguePlayer 堆脏）；背包开时常 `inv=1 menu=1` |
| **其他路径** | 旧内存 **cbt** 已废不上栏；**stp** 主路径是停止钮**像素** |

### 2.4 已装备工具 / 战斗装耐久

| | |
|--|--|
| **读到** | 工具名 + `Durability` / `MaxDurability`；战斗装同快照旁路 |
| **主链** | `EquipmentToolInventoryComponent` → `EquipmentTool` @ `Durability+0x20` |
| **配置 / 代码** | [`il2cpp_equip.json`](config/il2cpp_equip.json) · `il2cpp_equip.py` |
| **探针** | `历史探针il2cpp_equip_probe（本仓已移除）` |
| **证据** | 状态栏工具分栏常刷；[equip_durability_mem.md](equip_durability_mem.md)；插修吃 `statusbar_equip_cache` |
| **用法** | 栏上 `enrich=False`；轮询 `allow_scan=False` 只重读耐久 |

### 2.5 加工设施等级 + Altering 队列

| | |
|--|--|
| **读到** | 仍为四类加工设施、每类最多 5 格（完成 / 进行或排队 / 空）；单槽结束时间推剩余；关菜单可读 |
| **主链** | 堆扫 `AlteringWorkStatus`（`startAt`/`endAt`）；字典链易假命中，不作主路径 |
| **配置 / 代码** | [`il2cpp_facility.json`](config/il2cpp_facility.json) · `facility_queue.py` |
| **用法** | 生活调度 10 分钟扫；领取门闩看做完格数 |
| **注意** | 容量字典已接线，LIVE 尚未对拍。金属 `facility_type=0` 必须当 0 读，不能写成「没有」。见 [HISTORY.md](../../docs/HISTORY.md) |

### 2.6 道具/材料背包（Consumable）

| | |
|--|--|
| **读到** | 材料/消耗品 `DisplayName` + `Count`（sheet_id） |
| **主链** | `ConsumableInventoryComponent.ConsumableStacks`（key stride `0x28`） |
| **配置 / 代码** | [`il2cpp_consumable.json`](config/il2cpp_consumable.json) · `il2cpp_consumable.py` |
| **探针** | `历史探针il2cpp_consumable_probe（本仓已移除）` |
| **证据** | 投料前后材料 Δ；归档 [`bag_snapshot.json`](../life_loop/bag_snapshot.json)（例：2026-08-16 · 151 项） |
| **刷新** | `历史探针life_loop_export（本仓已移除）`（覆盖快照；计划用，不代替现场） |

### 2.7 背包负重

| | |
|--|--|
| **读到** | `Current` / `Max` float；`ratio` |
| **主链** | `InventoryWeightComponent` Max@`0x10` · Current@`0x14`（SC `+0x2D08` 或堆扫） |
| **配置 / 代码** | [`il2cpp_inventory_weight.json`](config/il2cpp_inventory_weight.json) · `il2cpp_inventory_weight.py` |
| **探针** | `历史探针il2cpp_inventory_weight_probe（本仓已移除）` |
| **证据** | 2026-08-13 实机约 `303.84/1060`；门闩 `ratio≥0.9` → `inventory_weight_near_full` 停采 |
| **用法** | `gather-once` / life_loop 整理门；读不到则按调用方 fail-closed 策略 |

### 2.8 生活技能等级 / 经验

| | |
|--|--|
| **读到** | 各门台服短名 + 等级 + 本级 `exp`（+ bonus） |
| **主链** | `CharacterLivingSkillComponent.LivingSkillState` → `LivingSkillData` stride 24 |
| **配置 / 代码** | [`il2cpp_living_skill.json`](config/il2cpp_living_skill.json) · `il2cpp_living_skill.py` |
| **探针** | `历史探针il2cpp_living_skill_probe（本仓已移除）` |
| **证据** | [living_skills.md](living_skills.md) 2026-08-16 样例 20 门；练技能成败认 `living_skill_exp_delta_ok` |
| **注意** | 「升 1 级还差」靠社群 `exp_table`，部分级未核 |

---

## 3. B 档 · 条件可用（探针/归档验过）

### 3.1 交易所看板（须先打开「交易所」列表）

| | |
|--|--|
| **读到** | 当页：品名、挂单量、最低价（NewMarket `CommonMarketBoardSummary`） |
| **配置 / 代码** | [`il2cpp_exchange.json`](config/il2cpp_exchange.json) · `il2cpp_exchange.py` / `il2cpp_exchange_boards.py` |
| **探针** | `历史探针il2cpp_exchange_boards_probe（本仓已移除）` |
| **证据** | 2026-08-14 消耗品页 73/73 有名；权威合并 [`exchange_catalog.json`](../life_loop/exchange_catalog.json)（728 行） |
| **不做** | 自动打开交易所、自动买卖；关着面板无行 |

### 3.2 製作配方表（Sheet 堆扫导出）

| | |
|--|--|
| **读到** | 配方 sheet、材料、经验、成品名 |
| **配置 / 代码** | [`il2cpp_craft_recipe.json`](config/il2cpp_craft_recipe.json) · `il2cpp_craft_recipe.py` |
| **探针** | `历史探针il2cpp_craft_recipe_probe（本仓已移除）` |
| **证据** | [`craft_recipes.json`](../items/craft_recipes.json)；必要条目 2026-08-20 il2cpp 核对 ✓ |
| **不做** | 脚本代点製作 UI |

### 3.3 角色战斗属性总览 + 已获称号

| | |
|--|--|
| **读到** | HealthMax / 攻防急速等汇总；称号 id+显示名列表 |
| **配置 / 代码** | [`il2cpp_char.json`](config/il2cpp_char.json) · `il2cpp_char.py` |
| **探针** | `历史探针il2cpp_char_probe（本仓已移除）` |
| **证据** | `char_combat_title.md`（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） 2026-07-26 样例（称号 15 等） |
| **不做** | 分项来源拆解、改称号、推送佩戴 |

### 3.4 符文/宝石背包（Socketable）

| | |
|--|--|
| **读到** | Socketable 堆栈名与数量（有实例时） |
| **配置 / 代码** | [`il2cpp_socketable.json`](config/il2cpp_socketable.json) · `il2cpp_socketable.py` |
| **探针** | `历史探针il2cpp_socketable_probe（本仓已移除）` |
| **注意** | 交易所名表旁路曾扫到 0 条；有背包实例才稳，勿空表瞎填 |

---

## 4. C 档 · 旁证 / 诊断（勿当产品主判）

| 方法 | 读到 | 探针 / 笔记 | 限制 |
|------|------|-------------|------|
| **MainHud 快捷钮** | Show/Hide/Combat、本地矩形 | `il2cpp_hud_main_icons_probe` · [hud_main_icons.md](hud_main_icons.md) | 无屏幕绝对坐标；栏上 **cbt** 可吃 icon，但不能单靠它修全 UI 误判 |
| **HudAction 行动钮** | 可见态 / 停钮旁证 | `il2cpp_hud_action` · [hud_action_icons.md](hud_action_icons.md) | **stp 主路径仍是像素**；无可靠读数则不上栏 |
| **染色 DyePalette（已退役）** | 历史盘宽高/通道/像素 Data；色标三色 | [退役记录](../../docs/HISTORY.md#2026-10-27) | 2026-10-27取消功能；无运行入口，配置仅保留指纹契约 |
| **按钮矩形枚举** | 堆内按钮触发框（启发式） | `il2cpp_button_hits_probe` | 诊断用；非稳定点击坐标源 |
| **UI 树一帧** | 运行时 UI 归档 | `il2cpp_ui_tree_probe` | 资料/对拍，非业务主循环 |
| **旧绝对地址坐标** | `mem_position.json` | `mem_position_scan` | 重启易失效；**禁止当主路径** |
| **UI 面板栈** | `UIStateStack.stateList` 场景名；旁路 `UIAPI.Stacking` | `il2cpp_ui_stack_probe` · [il2cpp_ui_stack.md](il2cpp_ui_stack.md) · [PRODUCT.md](../../docs/PRODUCT.md) | 2026-08-31 接线；栏上中文「界面参数」+ `stp`。未逐页实机对拍前 **不作** 成败主判 |

---

## 5. 刻意不靠内存主判的（对照）

| 现象 | 主判手段 |
|------|----------|
| 停止钮 / 动作中 `stp` | 停止钮 ROI 像素 |
| 战斗 UI `cbt`（栏上） | MainHud icon Combat/Show |
| 找附近 / 选详情物 / 认黑框 | 图像模板 / OCR 旁证 |
| 一键修理「修完了」 | 結束对话 + `dlg=0`（插修才强调耐久回升） |
| 投料/领取成败 | 背包材料或成品 **Δ**，不是队列好看 |

---

## 6. 一键复验清单

```bat
set PYTHONPATH=src
rem 须先打开交易所列表：
rem 配方归档：
```

常驻对照：`python -m mm_assist spawn-hidden -- watch --interval 0.5`

换客户端版本：重 dump → 改对应 `knowledge/ui/config/il2cpp_*.json` → 上表探针全绿再改业务。

---

## 7. 模块对照速查

| 能力 | 配置 | 实现 | 探针 |
|------|------|------|------|
| 坐标 | `il2cpp_position.json` | `il2cpp_position.py` | `il2cpp_position_probe` |
| 地区/界面 | `il2cpp_scene.json` | `il2cpp_scene.py` | `il2cpp_scene_probe` |
| 装备耐久 | `il2cpp_equip.json` | `il2cpp_equip.py` | `il2cpp_equip_probe` |
| 加工队列 | `il2cpp_facility.json` | `il2cpp_facility.py` | （状态栏 / autofarm） |
| 材料背包 | `il2cpp_consumable.json` | `il2cpp_consumable.py` | `il2cpp_consumable_probe` |
| 负重 | `il2cpp_inventory_weight.json` | `il2cpp_inventory_weight.py` | `il2cpp_inventory_weight_probe` |
| 生活技能 | `il2cpp_living_skill.json` | `il2cpp_living_skill.py` | `il2cpp_living_skill_probe` |
| 交易所 | `il2cpp_exchange.json` | `il2cpp_exchange*.py` | `il2cpp_exchange*_probe` |
| 製作配方 | `il2cpp_craft_recipe.json` | `il2cpp_craft_recipe.py` | `il2cpp_craft_recipe_probe` |
| 角色/称号 | `il2cpp_char.json` | `il2cpp_char.py` | `il2cpp_char_probe` |
| 符文背包 | `il2cpp_socketable.json` | `il2cpp_socketable.py` | `il2cpp_socketable_probe` |
| 染色盘（已退役） | `il2cpp_dye_palette.json`（保留指纹） | 已移除 | 已移除 |
| UI 面板栈 | `il2cpp_ui_stack.json` | `ui_stack.py` | `il2cpp_ui_stack_probe` |

共享字典遍历：`il2cpp_dict.py` · 进程/堆扫底座：`mem_il2cpp.py` / `mem_read.py`。
