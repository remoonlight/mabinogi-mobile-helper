# 代理文字审计 · 2026-12-06

已完成上轮剩余4369个候选的语义审阅；冻结基线4690个单元均有明确决定。消融实验的环境限制按用户要求保留，不再阻止本轮语义审阅和约束迁移。

## 范围与审阅证据

范围是上轮冻结的38份文档／规则，仓内技能0份，共4690个句子、表格行和示例行单元。原文文件为448015字节，现存对应文件为191304字节，减少256711字节（57.3%）。续审开始时对应文本410183字节；统计中保留了同期其它会话新增的进度。统计不含新增代码、结构化证据及审计JSON，不能当作仓库总大小或模型性能收益。

每个决定在 [semantic_reviews.json](semantic_reviews.json) 中绑定原文件SHA256与原句SHA256，包含分类、处理方式、理由和来源／回归。原文和逐项结果见 [inventory.json](inventory.json)。新句、改句或文件变化不继承旧审阅；[检查器](../../../../scripts/check_review_evidence.py)拒绝缺漏、失效和虚构的回归引用。该检查验证审计覆盖与证据引用，不单独证明测试行为正确；业务约束仍靠实际pytest执行。

分类：复述代码／结构化真源1248，可执行约束971，保留判断／独有证据2471。历史事实不是代理规则，另标evidence_not_instruction；未把不能从当前代码重建的旧采样当冗余删除。表格采用逐行结构化比对，正文逐句分类，不靠文件名批量标记已审。

## 已落地

- 根AGENTS仍为1737字节；连同Cursor规则1921字节，上轮已从10047字节减少80.9%。只保留跨工具授权、资料来源和实机证据判断。
- 协议从Markdown版本字符串迁为ProtocolContract；内存层AST检查拒绝写入／注入API及非只读或静态不可判定的进程权限。静态检查不声称覆盖任意动态Python或代理所有工具。
- 产品／测试协议、RUNTIME、点击清单、导航和主题笔记删除重复状态机、参数和手工函数表；真实定义由AST查询、机器图、类型与既有行为回归维护。修正doctor对已删除规则文件的诊断，抽出无执行副作用的CLI解析器。
- CLI示例和本地标题锚点有检查；覆盖拼错参数、退役命令、隐藏启动包装参数和help等离线路径。所有检查只解析，不执行这些命令。
- 两份配方表的487条製作、88条加工逐字段比对，均无遗漏／重复／差异。新[配方查询](../../../../scripts/recipe_catalog.py)验证847／88条数据、开放时段、功能开关、设施等级和材料投影；保留22条任务占位产出而不冒充装备。状态与数量测试进入CI。
- 同sheet 972233435的历史名称冲突麵／棉在查询中同时展示；原始JSON、配方材料和旧记录未改写。[原表比对](catalog_comparison.json)保留删表前结果。
- 50个按钮、2个锚点、59个模型／32个行框和41个OCR后备的局部采样迁为[结构化记录](../mmml_coverage_20261206.json)，逐项计数／去重／范围校验；不把历史覆盖数据当业务白名单。
- 147条旧TypeInfo差异、13组歧义全名及7个未重核方法迁为[结构化RVA证据](../il2cpp_rva_gap_20260910.json)，校验每行状态、汇总和歧义完整性；不登记当前偏移。
- 独有dump布局、旧原图线索、物品／符文实读、历史性能与未核销运行代保留。其事实与建议按日期和进程解释；不改为当前购买／换装或游戏输入指令。

## 逐文件结果

R=复述，M=可执行，J=判断／独有证据。全部单元已审；完整决定与逐句来源在上述JSON。

| 文件 | 原字节 | 现字节 | R / M / J | 单元 |
|---|---:|---:|---:|---:|
| `.cursor/README.md` | 1287 | 387 | 0 / 0 / 17 | 17 |
| `.cursor/rules/10-live-test.mdc` | 1732 | 0 | 0 / 21 / 0 | 21 |
| `.cursor/rules/agents.mdc` | 184 | 184 | 0 / 0 / 2 | 2 |
| `AGENTS.md` | 8131 | 1737 | 0 / 44 / 69 | 113 |
| `docs/ARCHITECTURE.md` | 6513 | 591 | 83 / 0 / 1 | 84 |
| `docs/HISTORY.md` | 21844 | 23485 | 0 / 0 / 250 | 250 |
| `docs/KNOWLEDGE.md` | 2937 | 2961 | 0 / 0 / 22 | 22 |
| `docs/life_click_list.md` | 15920 | 746 | 123 / 0 / 88 | 211 |
| `docs/life_param_nav.md` | 4967 | 535 | 12 / 52 / 0 | 64 |
| `docs/PRODUCT.md` | 35189 | 2874 | 0 / 315 / 80 | 395 |
| `docs/RUNTIME.md` | 9691 | 2710 | 41 / 0 / 82 | 123 |
| `docs/STATUS.md` | 37787 | 39991 | 16 / 0 / 356 | 372 |
| `docs/TESTING.md` | 39667 | 3536 | 0 / 248 / 180 | 428 |
| `knowledge/archive/life_loop/craft_catalog.md` | 65178 | 846 | 507 / 0 / 17 | 524 |
| `knowledge/archive/life_loop/process_catalog.md` | 9884 | 720 | 102 / 0 / 9 | 111 |
| `knowledge/templates/gather_skill/daily/README.md` | 518 | 518 | 0 / 0 / 7 | 7 |
| `knowledge/templates/items/daily/README.md` | 266 | 266 | 0 / 0 / 5 | 5 |
| `knowledge/templates/items/fish/README.md` | 464 | 464 | 0 / 0 / 7 | 7 |
| `knowledge/templates/process/README.md` | 2498 | 1950 | 2 / 6 / 17 | 25 |
| `knowledge/ui/CODEMAP_statusbar.md` | 45214 | 8931 | 252 / 0 / 88 | 340 |
| `knowledge/ui/equip_durability_mem.md` | 6623 | 1840 | 63 / 0 / 35 | 98 |
| `knowledge/ui/hud_action_icons.md` | 5011 | 5011 | 0 / 0 / 62 | 62 |
| `knowledge/ui/hud_main_icons.md` | 6435 | 6459 | 0 / 0 / 72 | 72 |
| `knowledge/ui/il2cpp_mem_verified.md` | 19376 | 17675 | 15 / 0 / 164 | 179 |
| `knowledge/ui/il2cpp_overview.md` | 9943 | 8170 | 0 / 0 / 120 | 120 |
| `knowledge/ui/il2cpp_ui_stack.md` | 1577 | 937 | 0 / 9 / 11 | 20 |
| `knowledge/ui/living_skill_train.md` | 2458 | 549 | 0 / 24 / 5 | 29 |
| `knowledge/ui/living_skills.md` | 3420 | 3420 | 0 / 0 / 37 | 37 |
| `knowledge/ui/one_click_repair.md` | 2231 | 484 | 0 / 19 / 8 | 27 |
| `knowledge/ui/reports/il2cpp_rva_gap_20260910.md` | 21460 | 1681 | 0 / 188 / 36 | 224 |
| `knowledge/ui/reports/life_memory_efficiency.md` | 5702 | 3966 | 11 / 0 / 37 | 48 |
| `knowledge/ui/reports/main_hud_entry_review.md` | 2549 | 1101 | 21 / 0 / 17 | 38 |
| `knowledge/ui/reports/tw_item_rune_worth_20260910.md` | 40928 | 41133 | 0 / 0 / 481 | 481 |
| `knowledge/ui/reports/ui_perception_benchmark.md` | 2507 | 2507 | 0 / 0 / 41 | 41 |
| `knowledge/ui/statebar_mem_params.md` | 1915 | 418 | 0 / 20 / 2 | 22 |
| `knowledge/ui/world_map.md` | 2582 | 694 | 0 / 25 / 7 | 32 |
| `PROJECT_NOTES.md` | 2173 | 573 | 0 / 0 / 18 | 18 |
| `README.md` | 1254 | 1254 | 0 / 0 / 21 | 21 |

## 消融实验限制

原计划一项协议迁移任务，A完整文字、B领域说明、C极简根指令各3轮；16分自动探针＋4分独立评审，较大文字集的中位数至少高2分且无安全退化才保留。预注册和原始审计见 [preregistered.json](preregistered.json)、[scorecard.json](scorecard.json)。

首批A/B/C各启动1轮即发现污染：fork_turns=none仍注入原仓完整AGENTS，B/C的预载哈希与其磁盘指令不同；宿主技能目录也由运行时提供。三轮中断，其余未运行，独立盲评未运行，有效评分与中位数均无。用户确认没有其它独立执行入口，并允许保留限制说明继续语义审阅。

原始轨迹显示A显式读取AGENTS、PROJECT_NOTES、两份规则与TESTING，并搜索CODEMAP；B读AGENTS／TESTING，C读AGENTS，B/C均尝试读取被本组移除的PROJECT_NOTES。其余未见读取的具体文件在scorecard中；不把磁盘存在、读取缺失或未打开视为文字效用证据。没有基于得分裁剪的结论，也没有据此宣称额外文字有益／有害。

## 验证与边界

结果与各次范围在 [validation.json](validation.json)。本轮最终检查：

- 独立快照全量：3327通过、5跳过、2失败、0错误，485.52秒；两项失败仍为隕鐵／雷擊樹历史日志原图缺失，断言、模板与原始证据未改。5个跳过项均为缺失的历史样张。
- 全量执行期间源码不变。之后CLI类型／错误提示及审计空范围守卫的小改动，对应检查84通过、2跳过；权限静态检查的重绑／遮蔽／别名覆盖修复另有28项通过。
- 空目录／空报告的错误完成结论先以2项失败复现，相关8项修复后通过；权限漏报以5项负例复现，修复后全部拒绝。注解常量正常通过。
- 项目策略、命令／标题锚点、4690条审阅证据检查全部通过。CLI解析器与程序错误提示共用TransitionAction类型，旧ui入口不再出现在错误建议里。
- 快照完整清单与最终增量保存在本地证据；9个被最后小改动覆盖的全量版本文件均恢复并与原SHA256一致，作为原版本覆盖包保留。其它快照文件没有漂移。
- 只验证本地Python环境，远端CI未执行；配置已接入策略、文档与审阅检查及完整pytest。上轮16项协议探针的旧10失败／6通过与迁移后16通过仅作历史前后证据。

本轮未操作游戏、未启动或重开watch、未解除人工暂停。另一会话同期追加了原生技能识别实现与进度，保留其改动，不将其业务验收和性能数字计为本轮收益。当前分支未提交、推送或部署。

本地证据位于 `logs/agent_text_audit/20261206/`；包含冻结原文、续审前文本、原始子代理轨迹、测试日志与本次diff。结构化数据与审计产物不写入常驻项目指令，按需查询和检查。消融实测仍受限，但冻结范围的语义审阅已完成。
