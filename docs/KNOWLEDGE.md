# 知识资料索引

安装和其他文档见[项目入口](../README.md)。

## 运行资料与代码入口

- `knowledge/ui/config/`与`contracts/`：当前配置、客户端登记和切页契约；加载位置见 `src/mm_assist/knowledge_paths.py`。协议契约在 `src/mm_assist/safety/protocol.py`，自检不依赖 Markdown。
- `knowledge/templates/`、`knowledge/items/`：模板、裁剪注册、配方和材料链；原图、sidecar 及回归夹具成组保留。
- [代码地图](../knowledge/ui/CODEMAP_statusbar.md)：显示、即时认页、输入和调度的函数定位；[单次动作账本](../knowledge/ui/CODEMAP_statusbar.md#单次执行的读取与识别账本2026-10-25)区分业务核心、共享门控和轮询增量。
- [页内导航](life_param_nav.md)、[点击清单](life_click_list.md)：页面关系、执行和控件。
- [IL2CPP总览](../knowledge/ui/il2cpp_overview.md)、[内存能力与证据](../knowledge/ui/il2cpp_mem_verified.md)、[UI栈](../knowledge/ui/il2cpp_ui_stack.md)：偏移来源、读取方式与实采。
- [状态栏字段](../knowledge/ui/statebar_mem_params.md)、[工具耐久](../knowledge/ui/equip_durability_mem.md)、[生活技能](../knowledge/ui/living_skills.md)、[训练](../knowledge/ui/living_skill_train.md)、[地图](../knowledge/ui/world_map.md)、[修理](../knowledge/ui/one_click_repair.md)：各主题唯一实现说明。染色退役依据统一见[历史决定](HISTORY.md#2026-10-27)。

## 配方与资料版本

- [加工清单](../knowledge/archive/life_loop/process_catalog.md)、[製作清单](../knowledge/archive/life_loop/craft_catalog.md)：台服留存版本按开放字段筛选的 57 条加工及 487 条製作。
- [加工索引](../knowledge/life_loop/process_db_index.json)、[经验表](../knowledge/life_loop/exp_table.json)、[背包快照](../knowledge/life_loop/bag_snapshot.json)、[交易所归档](../knowledge/life_loop/exchange_catalog.json)和[韩服对照](../knowledge/life_loop/kr_unverified.json)是历史资料。
- [山崩材料配方](../knowledge/items/mountain_elixir_materials.json)记录 10 月 6 日的演算。当前 40 份成品目标及逐层扣库存逻辑见 [PRODUCT](PRODUCT.md) 和 `life_plan/elixir_reserve.py`。

角色解锁、价格、兑换资格、穿戴与掉落以当期实采为准。读取耗时与请求次数只描述对应路径。产量、经验效率与配装伤害各自需要实测。

## 保留的专项成果

- [主界面方法B采证](../knowledge/ui/reports/main_hud_entry_review.md)、[加工及製作Tab模板](../knowledge/templates/process/README.md)。
- [内存读取基准与备料对照](../knowledge/ui/reports/life_memory_efficiency.md)、[感知基准](../knowledge/ui/reports/ui_perception_benchmark.md)。
- [RVA历史对照](../knowledge/ui/reports/il2cpp_rva_gap_20260910.md)、[台服物品／符文资料](../knowledge/ui/reports/tw_item_rune_worth_20260910.md)。
