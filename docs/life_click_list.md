# 页面与业务入口

页面及可走边以 [切页机器契约](../knowledge/ui/contracts/ui_transition_graph.json) 为准；业务派发在 [execute.py](../src/mm_assist/life_plan/execute.py)，可投配方在 [recipes.py](../src/mm_assist/life_plan/recipes.py)。不再维护独立的手工点击白名单。

```powershell
python scripts/code_symbols.py ensure_node execute_facility_feed execute_facility_claim execute_repair
```

2026-12-06的部分按钮、技能模型及OCR后备观察保存在 [结构化覆盖记录](../knowledge/ui/reports/mmml_coverage_20261206.json)，逐项计数由 [本地归档检查](../knowledge/archive/test_evidence_manifest.json)校验；该记录不提供输入授权。实际操作与验收见 [TESTING](TESTING.md)。
