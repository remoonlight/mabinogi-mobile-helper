# HUD 行动钮图标（停止 / Space）

2026 年 8 月的图标、类型和只读采证。当前停止态入口为 `memory/readers/hud_action.py` 和 `perception/state_ui.py`。

> 更新：2026-08-01  
> 样例：右下浅绿圆底 + 白方角停 + `Space` 键位（移动中「停止」）  
> 参考裁切：``ref_stop_space_user.png``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)）（用户 2026-08-03）
> **反例**（绿/Space 但非停）：``ref_space_hand.png``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） 举手 · ``ref_space_bird.png``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） 鸟 · ``ref_space_fish.png``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） 钓鱼
> 像素：须 **实心白方**（高 extent/fill）；**禁止**仅 OCR `Space` 判停。
> 范围：MainHud `HudAction*` 家族；非整包 UI 图标

## 一句话

资源侧可导出 `_ref/ui_archive/samples/hud_action/`（严过滤贴图 + 实机 ROI + 用户参考图）；内存侧可读 **显示参数**（`IsVisible` / `ControlKeyId` / `interactable`）与 **本地矩形**（`RectTransform +0xB8`）。屏幕客户区绝对 XY 仍未解（同 `button_hits.md`（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)））。

## 资源

| 项 | 路径 / 命令 |
|----|-------------|
| 名录 | `_ref/ui_archive/assets_ui.jsonl`（本轮 `rows=617`） |
| TypeInfo 抽表 | `_ref/ui_archive/hud_action_typeinfo.json`（88 条 HudAction*） |
| 样张目录 | `_ref/ui_archive/samples/hud_action/`（gitignore） |
| 严过滤导出 | `EnhanceGauge_*.png` ×2（mainhud 包内可解码纹理很少） |
| 对照 | `ref_stop_space_user.png`（用户裁剪）· `roi_travel_live.png`（`TRAVEL_ROI` 实机） |

```bat
set PYTHONPATH=src
```

说明：停止图标本体多半在图集/动态 `IconHandle` 里，包内明文 Texture2D 名几乎无 `Stop`；**像素对照以 ROI/用户图为准**，包内目前只稳拿到 mainhud 相关 gauge 等贴图。

## dump 类型（关键）

| 类型 | TypeInfo RVA | 显示/位置相关字段 |
|------|--------------|-------------------|
| `HudActionUIComponent` | `0x79f5ab0` | `IsVisible@0x42` · `IsTweening@0x43` · `IsNeedUpdate@0x44` · `cooldownRemaining@0x68` |
| `BasicHudActionButtonControl` | `0x79831e0` | `baseControl@0x18` · `iconControl@0x20` · `ControlKeyId@0x38` |
| `CombatHudActionButtonControl` | `0x7aa0890` | 同 Basic 布局 |
| `BaseHudActionButtonControl` | `0x797dcb8` | `IsVisible@0x28` · `Button@0x38` → `ButtonControl` |
| `HudActionUIData` | `0x79f6190` | Main/Sub/Interaction 槽列表 |
| `BasicHudActionButtonData` | （见 typeinfo） | `Id` · `Priority` · `ControlKeysId` · `IconHandle` |
| `InteractHudActionData` | `0x79d8a20` | 交互/停走类数据（无独立 ButtonControl 类型） |

配置：[`il2cpp_ui_priority.json`](config/il2cpp_ui_priority.json) 已登记 HudAction / Basic / Base / Combat。

## 内存：显示参数 + 位置

```bat
set PYTHONPATH=src
```

实现：``il2cpp_hud_action.py``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)）

| 读口 | 含义 |
|------|------|
| `ui_components[].IsVisible` | 行动钮层是否显示 |
| `ui_components[].IsTweening` / `IsNeedUpdate` / `cooldownRemaining` | 动画/冷却等显示态 |
| `buttons[].control_key_id` | `ControlKeysSheetId.Id`（键位表；Space 等） |
| `buttons[].base_visible` | 单钮是否可见 |
| `buttons[].interactable` / `enabled` | 可点 / 启用 |
| `buttons[].rect` | 本地 `(x,y,w,h)`，常见 **-64,-64,128,128**（相对 pivot） |

链：`*HudActionButtonControl.baseControl.Button` → Graphic → `RectTransform` native **`+0xB8`**。

### 实机一帧（2026-08-01）

`hud_action_20260801T100822Z.json`：

- `HudActionUIComponent`：**1** 个 `IsVisible=true`（另有幽灵已过滤）
- `BasicHudActionButtonControl`：`base_visible=true` 且 `rect=local 128×128`、`interactable=true`、`enabled=true`
- `client` 以当前找窗为准（例 960×720）；设计坐标常 1920×1440

## ROI 对照

像素/OCR 兜底：``hud_sense.TRAVEL_ROI``（外部主仓或历史缺失；见 [资料缺口](../../docs/HISTORY.md#已知资料缺口)） `(0.70,0.78)–(1,1)`。

## 明确未做 / 限制

- 当时的参数行由 `ui_fine.format_ui_stop_hint` 提供 `stp` 和 `act`
- 未把图标模板接进 `detect_travel_state`
- 未解世界矩阵 → 客户区点击坐标（local rect 仅尺寸/相对 pivot；ROI 用 `TRAVEL_ROI` 标定左上）
- 包内停止图标 Texture2D 明文极少；继续挖需图集/Sprite 切片或运行时 `IconHandle`
- 不提交 `_ref/` 大图
- 堆上常见 `base_visible` 幽灵（无 rect/不可点）→ 摘要须过滤
