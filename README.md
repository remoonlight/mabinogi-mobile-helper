# mabinogi-mobile-helper

台服《瑪奇 Mobile》PC 助手。通过只读内存和客户区截图识别界面，常驻状态栏提供生活备料、执行记录与一键修理。

## 安装与启动

Windows 10 / 11，Python ≥ 3.11。客户端及本仓读取配置须匹配[支持表](knowledge/ui/config/il2cpp_client_builds.json)。

```bat
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
scripts\start_state_watch.bat
```

启动脚本重开本仓状态栏。实机操作按[测试协议](docs/TESTING.md)执行。

鼠标卡住或被锁时：

```bat
set PYTHONPATH=src
python -m mm_assist mouse-unlock
```

## 资料入口

- [产品规范](docs/PRODUCT.md)与[当前状态](docs/STATUS.md)
- [运行命令](docs/RUNTIME.md)与[测试协议](docs/TESTING.md)
- [实现架构](docs/ARCHITECTURE.md)与[知识索引](docs/KNOWLEDGE.md)
- [历史决策](docs/HISTORY.md)与[工作约定](AGENTS.md)
- [项目统一说明](PROJECT_NOTES.md)

生产代码在 `src/mm_assist/`，离线测试和回归夹具在 `tests/`，运行资产在 `knowledge/`。本地 `logs/` 保存运行记录与可复核的实测证据。

## 离线验证

日常修改只运行相关测试文件或用例做专项回归；只有提交到 Git 云端（推送／PR）时才做全量回归：

```bat
.\.venv\Scripts\python.exe -m pytest
```

完整回归使用 `tests/fixtures/`。
