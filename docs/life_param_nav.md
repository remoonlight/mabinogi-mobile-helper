# 导航入口

允许边与验收状态见 [机器图](../knowledge/ui/contracts/ui_transition_graph.json)。当前导航目标由 `ui_logic.UiTarget(page, skill_id, facility, item_name)` 表示，`prepare_to` 与 `ensure_node` 共用这一个参数。业务调用示例：

```python
prepare_to(UiTarget("facility_recipe", facility="metal", item_name="合金鋼錠"), grab=grab, click=click)
```

当前导航定义：

```powershell
python scripts/code_symbols.py resolve_navigation ensure_node prepare_to
```

输入后独立验页、晚到结果与两次门闩由 [test_nav_late_verification.py](../tests/test_nav_late_verification.py)及相关执行器回归检查；不复制等待、焦点和控件定位算法。业务入口见 [点击清单](life_click_list.md)，实机操作见 [TESTING](TESTING.md)。
