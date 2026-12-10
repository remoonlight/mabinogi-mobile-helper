# 练采集入口

当前目标、等级上限与过滤在 [recipes.py](../../src/mm_assist/life_plan/recipes.py) 和 [planner.py](../../src/mm_assist/life_plan/planner.py)；选择及批次边界由 [训练回归](../../tests/test_highest_training.py)与 [批次回归](../../tests/test_life_batch_boundary.py)检查。旧8月推荐和独立Runner不定义现行调度。

实际产品取舍见 [PRODUCT](../../docs/PRODUCT.md)，操作与业务验收见 [TESTING](../../docs/TESTING.md)，已实测范围见 [STATUS](../../docs/STATUS.md)。
