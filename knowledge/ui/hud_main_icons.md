# MainHud 快捷钮图标（背包 / ESC / 左下 / …）

当前HUD读者沿当前角色组件读取控件与可见态，客户区矩形由已登记Transform矩阵计算；下方8月资料作为历史线索保留。

## 当前只读核对（2026-12-07）

源码`2a6e5a78b52cded7`使用`FrameworkSingleton → SystemContainers／SingularEntity → 当前UIComponent.ui → ButtonControl`，核对ButtonSlot与RaycastTarget的绑定。可用性包含模块层、活动图形、控件启用／交互、输入阻止和canExecute。背包／快捷钮还核对组件buttonState与MainHudButtonControl.currentState；摄影机直接读取ButtonControl，不把其交互状态当成MainHudButtonState。

当前游戏43568、客户区1920×1440的只读矩形如下；运行时每次从当前控件计算，此表记录本轮样本。

| 控件 | 客户区矩形xywh |
|---|---|
| 背包（I） | 1562.4, 1284, 117.6, 117.6 |
| 選單（ESC） | 1558.8, 0, 117.6, 116.4 |
| 快捷鈕（K） | 1416, 1284, 117.6, 117.6 |
| 鏡頭（End） | 1480.8, 19.2, 76.8, 76.8 |

菜单原始布局上沿略超客户区，输出的是可见交集。四处与另存原始截图目视对应；本轮0输入、1截图，无点击或业务结果验收。旧扫堆接口在同一进程返回32个候选且无有效矩形，新读者返回4个当前控件。

原始字段与当前入口独立读数：`logs/life_verify_20261001/mmml_reduce_20261206_hud_owner_final_live.json`；截图及哈希：同前缀`hud_owner_frame.{png,json}`；实际字段回放：`tests/fixtures/prefab_controls/hud_owner_20261207.json`。HUD捕获接口时延与固定八入口完整识别链分别记录。

源码`ae64a019180209b7`把同一采集实现接到`Il2CppUiStackReader.read_hud_ui`，输出Unity控件事实。后台前后配对发布后，主界面认页、菜单标记及菜单／背包导航边可直接消费当前矩形。回放使用上面的真实字段，覆盖页面遮挡、控件隐藏／禁用、进程／窗口改变和迟到结果；快捷鈕仍不代表製作入口。 当前watch9160的主界面发布原样保存在`logs/life_verify_20261001/mmml_reduce_20261206_hud_nav_resident.json`，原生菜单标记为`(1618,58)`；本轮未点击。

> 更新：2026-08-01  
> 当时采用资源解包素材，未采用用户裁剪；这是8月方案来源，不是当前资产采集规则。

## 内存：位置与出现机制（2026-08-01 实机）

> 探针：`历史探针il2cpp_hud_main_icons_probe（本仓已移除）`
> TypeInfo：`knowledge/ui/config/il2cpp_ui_priority.json`

### 出现机制（不是贴图指针）

各快捷钮是 **SingularComponent**，每帧 `Update(..., HudUIVisibleComponent, …)` 决定显隐：

| 状态 | 值 | 含义 |
|------|----|------|
| `MainHudButtonState.Show` | 1 | 显示 |
| `Hide` | 2 | 隐藏 |
| `Combat` | 3 | 战斗态样式/显隐 |
| `isMainHudModularUIVisible` | bool | MainHud 模块层是否挂着 |
| `MainMenu…isVisible` / TopRight `isVisible` | bool | ESC / 右上组可见 |

驱动源：**`HudUIVisibleComponent`**（粗层）+ 战斗/解锁/教程/シナリオ/CraftingHub 红点等。  
**没有**「内存里挂着 Icon_Menu 贴图路径」；贴图在 UI prefab/资源里，运行时只改 Show/Hide。

### 位置链（本地矩形；屏幕 XY 未齐）

```
*UIComponent.ui
  → *ButtonUI.buttonControl（Inventory 在 UI@0x20，其余多在@0x18）
    → MainHudButtonControl.buttonControl@0x28
      → ButtonControl → Graphic → RectTransform native local@+0xB8
```

右上摄影机：`MainHudTopRightButtonSetUI.cameraButtonControl@0x30` → 直达 `ButtonControl`。  
`ObjectRectKeys.Hud_InventoryButton` 存在，但是服务表键，**尚未**接到客户区坐标。

### 与「界面参数」的关系（实机对照 2026-08-01）

界面参数来源（既有）：`inv`←`InventoryVisibleData` · `menu`←`HudUIVisible` · `dlg`←`HudUIStep=12` · `hub`←CraftingHub。  
**不是**从 Icon 矩形反推；Icon 状态是**旁证**。

| 界面参数 | Icon / 可点区 期望 | 本帧实据（menu=0 inv=0 非战斗） |
|----------|-------------------|--------------------------------|
| `menu=0` 清 HUD | ESC `Show`+`interactable`；`modular=true` | MainMenu **Show** · interactable **True** · local 98² |
| `inv=0` | 背包钮可见可点（非战斗） | Inventory **Show** · interactable **True** · local 98² |
| `inv=1` | 背包面板开；钮仍可能 Show（入口态另议） | 未在本帧采 |
| `menu=1` | 菜单层；粗 HideAll/Step=4；部分钮可能 Hide/不可点 | 未在本帧采 |
| 战斗 / Combat 态 | 曾见 Inventory/LeftBottom **`Combat`+interactable=False** | 与 `combat_state=NonCombat` 时的 **Show+可点** 成对区分 |

与 ROI（`roi_overrides` 归一化，按 **1920×1440**）对照：

| ROI | 客户区 px (xywh) | 内存 local 可点 | 关系 |
|-----|------------------|-----------------|------|
| `hud.menu_esc` | ≈(1592,30,60,78) | Menu **98×98** | **同位钮**；ROI 是标定点击框，比 Button 本地框略小，**有绝对位置**；内存目前只有相对 pivot 的尺寸 |
| `hud.end_cam` | ≈(1492,34,55,78) | TopRight camera **64×64** | **同位钮**；同理 |
| `hud.home` | ≈(1406,30,55,78) | （TopRight 组内其它钮，本探针只跟了 camera） | ROI 有、内存未单拆 |
| （背包/左下） | schema **无** 独立 `hud.inventory` ROI | Inventory / LeftBottom **98×98** | 内存有、ROI 缺；位置仍靠 overlay/手点 |

结论：

1. 当时用 inv/menu/dlg/hub 判界面；Icon 的 `Show`/`interactable`/`Combat` 用来**交叉验证**「现在是不是清 HUD」。
2. **可点区域**：内存给出**命中盒尺寸**（98/64）；ROI 给出**客户区位置+略小框**；二者应对同一控件，**尚未合成**「内存→客户区 xy」。
3. 窗口 API 曾报 960×720（半分辨率）时 ROI 换算会偏；以 `game_frame` **1920×1440** 为准。

---

## 贴图结论

|------|--------|------|------|
| 黄圆背包 | `Icon_Inventory` + `Icon_Inventory_Default_BG` | `AssetPackages/0615.blob`（多段 UnityFS） | `hud_icons_unpacked/Icon_Inventory_*` · `*_Default_BG_*` |
| ESC 三横线 | **`Icon_Menu`** | **`MabinogiMobile_Data/resources.assets`**（不在 AssetPackages 明文） | `Icon_Menu_64x64_Texture2D.png` |
| 双手托星 | `Icon_Class_gstar_x2` | `0615.blob` / commonicon | `Icon_Class_gstar_x2_196x196_*` |
| 托宝石（製作向） | `Icon_Crafting_x2` | 同上 | `Icon_Crafting_x2_104x98_*` |
| 摄影机 End | 未找到独立 `Icon_*`；包内 `End_Cam`/`end_cam` 为技能镜头/prefab 串，非 HUD 贴图 | — | 待定（或 overlay ROI） |

工具：`PYTHONPATH=src python scripts/verify/unpack_hud_icons.py`（exit 0 须同时有 Inventory + Menu）。

## 解包要点

1. **`*.blob` = 多段 UnityFS**：魔数 `BAC3A9E5`，偏移 4 的 u32 = 第一段起点，其后为段边界表。
2. **`Icon_Menu`**：主来源 `resources.assets`；AssetPackages 明文难搜，但 UnityPy 在 **`0053.blob`** 亦可解出。  
3. **index 布局**（已校正）：`version(u32=BAC3A9E6)` + `contentCount` + `FileContentInfo[cc]`（各 4B：`BlobKey`+`IndexInBlob`）+ `depCount` + `DependencyItem[]` + `CompressedPathTable`。  
   例：`Icon_Inventory` → contentId **157548** → blob **615** / seg **812**。
4. **ResourcesPackage**：XOR obfuscator → u32 长度 → raw deflate；产物多为 SJON，不是这批 HUD 贴图主来源。实现：`mm_assist/pack_obfuscator.py`。

成果摘要：过程 RESULT 已删；结论见本文与 [HISTORY.md](../../docs/HISTORY.md)。

## dump 线索（按钮 ↔ prefab）

| 用户举例 | prefab / 类型 |
|----------|----------------|
| 黄圆背包 +1 | `MainHud_InventoryButton.prefab` · `InventoryButtonUI*` |
| ESC 三横线 +红点 | `MainHud_MainMenuButton.prefab` · `MainMenuButtonUI*` |
| 左下 +K | `MainHud_LeftBottomButton.prefab` · `MainHudLeftBottomButtonUI*`（製作红点依赖 CraftingHub） |
| 摄影机 End | `hud.end_cam` ROI（overlay）· PhotoMode 相关 |

## 相关

- 行动钮（停止/Space）：[`hud_action_icons.md`](hud_action_icons.md)  
- 按钮矩形：``button_hits.md``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)）
- 资源总览：``ui_archive.md``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)）
