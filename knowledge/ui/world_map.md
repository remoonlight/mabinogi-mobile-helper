# 修理地图来源

固定升层坐标取 [map_navigation.json](config/map_navigation.json)。大陆地点和城镇NPC的位置读取活动地图标记池，按原生矩形及当前排除区规划拖动，以当前地图资源和目标位移核对结果。[ulara](../maps/ulara/)中的原图、旧图鉴变换与pin保留作历史证据。

地图标记、身份、资源变化和几何入口见 [map_ui.py](../../src/mm_assist/memory/readers/map_ui.py)、[map_atlas.py](../../src/mm_assist/nav/map_atlas.py)与[地图回归](../../tests/test_repair_world_map_resource.py)。导航后衔接[修理](one_click_repair.md)，实机操作见 [TESTING](../../docs/TESTING.md)。
