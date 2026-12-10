# 项目 Agent 配置

自动规则入口为 [AGENTS.md](../AGENTS.md)。协议契约在 `src/mm_assist/safety/protocol.py`，运行时不读取规则或 Markdown；实机操作见 [TESTING](../docs/TESTING.md)。

项目 [mcp.json](mcp.json) 默认关闭服务。仅在当前任务确实需要且现有工具不足时启用项目项，用后恢复；不改全局配置或插件。
