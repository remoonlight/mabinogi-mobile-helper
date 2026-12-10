# UI栈读取与认页边界

实现：`src/mm_assist/memory/readers/ui_stack.py`；配置：[il2cpp_ui_stack.json](config/il2cpp_ui_stack.json)。偏移依据见[IL2CPP总览](il2cpp_overview.md)，当前客户端绑定见[RUNTIME](../../docs/RUNTIME.md#内存版本与字段核对)。

## 当前读取链（2026-12-07）

`PresentationSingleton`的静态当前实例关联`UIStateService → stackGroup`。读取`stackTable/apiTable`的完整8层，核对每层`UIStateStackAPI.stack/stackType`后解析实际`stateList`；集合版本、字段元数据和使用的字节在结束时复核。`CampfireUIState/ReviveUIState`继续检查原有激活字段，空栈需两次完整新鲜读取；强制读取失败时不复用旧的已确认空栈。原堆扫描与候选排序已删除，UIAPI玩家／地图listener关联保留。

新TypeInfo RVA来自同客户端`scratch/statusbar_20261125/dump/script.json`的`PresentationSingleton_TypeInfo`，当前游戏43568原始字段保存在`logs/life_verify_20261001/mmml_reduce_20261206_ui_roots_current_v2.json`；最终源码、完整回归及8次只读结果见同前缀`ui_roots_checkpoint.json`。实机范围仅当前主界面栈读取；菜单／业务动作和常驻新链尚未实测。

## 历史实采（2026-09-04）

- 主界面样本：TutorialTooltipUIState。
- 系统菜单：SideNavigationUIState与HudUIStepState，可伴Tutorial。
- 背包：EquipmentInventoryUIState、HudUIStepState、UILayerHideState。
- 对话：DialogueInteractionUIState与HudUIStepState。
- 製作壳：CraftingHubUIState与HudUIStepState；具体Tab由当前选中值及图像确认。

这些记录保存当日原始类名组合。当前认页规格只认[PRODUCT](../../docs/PRODUCT.md#状态栏认页与内存行req_ui_params)，实际调用见[CODEMAP](CODEMAP_statusbar.md)，门控与回归见[TESTING](../../docs/TESTING.md)。
