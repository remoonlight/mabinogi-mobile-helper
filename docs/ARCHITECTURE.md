# 架构依据

实现入口：[命令](../src/mm_assist/cli.py)、[路径](../src/mm_assist/knowledge_paths.py)、[协议契约](../src/mm_assist/safety/protocol.py)。边界检查在 [check_agent_policy.py](../scripts/check_agent_policy.py) 与 [架构测试](../tests/test_architecture_boundaries.py)，离线回归由 [CI](../.github/workflows/check.yml) 执行。

保留的偏移来源：`MMList.Count` 位于 `+0x1C`，依据 dump 的 `get_Count` 实机指令 `8B 41 1C C3`；`+0x18` 是版本号。其余内存依据见 [IL2CPP记录](../knowledge/ui/il2cpp_mem_verified.md)。
