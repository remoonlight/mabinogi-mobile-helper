# 运行环境

安装与启动见 [README](../README.md)。命令由 [CLI解析器](../src/mm_assist/cli.py)生成；下面示例由 [检查器](../scripts/check_doc_commands.py)解析，检查不会连接游戏或派发命令。实机操作遵循 [TESTING](TESTING.md)。

## 命令

```powershell
python -m mm_assist --help
python -m mm_assist capture --help
python -m mm_assist benchmark memory --help
python -m mm_assist transition-accept --help
python -m mm_assist memory-audit --help
```

常驻状态栏从 `scripts/start_state_watch.bat`启动；桌面快捷方式用 `watch --install-shortcut`。鼠标锁住时执行 `python -m mm_assist mouse-unlock`。本仓不会热更新运行中的Python代码，修改后重开加载；新进程不能冒充旧代恢复或重发已发动作。

状态栏文件指令仅支持开始、恢复、脱困和单场景测试；禁止文件暂停，旧的pause文件也直接丢弃。文件脱困不会暂停正在运行的计划；需要暂停时使用界面的「暂停」或「停止操作」。

开始指令可通过 `request_life_cmd("start", task=LifeTask("fishing"))` 启动钓鱼；专项参数只接受钓鱼模式、0～9999次数和布尔前台选项，沿原状态栏启动与输入门执行。未带task仍启动普通生活备料，其它专项和文件暂停不扩展。

`benchmark`保留只读内存基准；图像／OCR基准`perception`及其选项已退役。原始采图和正式切页验收入口保留。

`capture`与`validate`保留`pair`／`transition`。菜单按钮、通用按钮裁图及HUD入口图像校准命令已退役；旧HUD校准任务直接返回退役状态。

整帧OCR任务`readonly_snap_ocr`与菜单图像对拍`menu_icons`已退役。`readonly_ui_fine`只读内存和当前UI栈，停止状态或製作页证据不足时保持未知；旧菜单图像任务在采样前拒绝。

纯离线切页预览：

```powershell
python -m mm_assist transition-accept run --suite gather_plus_menu --skill woodcut --dry-run
```

实机切页另外要求 `MM_TRANSITION_ACCEPT=1`、`MM_LIVE_BENCHMARK=1`和 `--live`，沿原常驻watch与租约执行；promote须人工确认。它不是采集业务runner。

## 内存版本与字段核对

三文件／配置登记在 [支持表](../knowledge/ui/config/il2cpp_client_builds.json)。诊断build／layout只检查候选，不批准版本；runtime只读诊断要求当前watch就绪。参数以 `memory-audit --help`为准。

取得当前客户端的独立读取和认页配对证据后，才登记三文件哈希、配置摘要与证据。修改登记／偏移后重开watch并记录进程、运行代、源码和独立资产；不能由旧探针或堆候选自行批准。

## 生活备料内存效率复验

```powershell
.venv/Scripts/python.exe scripts/verify_life_memory_efficiency.py --out logs/life_verify_20261001/memory_efficiency/offline.json
```

默认离线。只读实机加 `--live`前，用户摆好现场且现有状态栏与必要组件就绪；复用它采一次快照，不启动输入任务。来源与历史测量见 [效率记录](../knowledge/ui/reports/life_memory_efficiency.md)。

## 生活备料执行记录

在状态栏打开「执行记录」，刷新查看；保留与阶段计时由 [execution_records.py](../src/mm_assist/life_plan/execution_records.py)维护。普通「生活备料」新开始，调试入口选择失败暂停；「恢复」沿用原模式，不能用新开始代替恢复。

需要调查指针时，在 `config.yaml` 的window段设置 `input_trace: true`并重开；关闭时移除或改为false后重开。轨迹写入同一执行记录，不另开输入线程。客户区定位、界面耗时及日志字段从当前代码查询，不维护手工字段表。
