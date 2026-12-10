# 加工与製作Tab模板

运行时配方与动作模板由本目录 `catalog.json` 索引。六卡位于 `knowledge/templates/craft_hub/card_*.png`，登记素材使用游戏原图。

高級布料+及傷痕花粉末的原图、裁剪、尺寸与SHA256见同名JSON；傷痕花粉末保留1912／1920宽旧视野与2026-12-05下翻后视野，用户提供的下翻前整窗和客户区变换继续保留。匹配和禁止OCR后备由配方原图回归检查。

## 方法B登记

设置PYTHONPATH=src后，`python -m mm_assist capture ui-button --queue process`采加工配方及动作模板；人手摆画面并框选，不发脚本键鼠。重采保留原图、客户区大小、裁剪坐标／注册变换及来源哈希；同名短料／长料和错误设施回归必须拒绝。

藥品现有配方与原图登记保持，不能按旧8月「未采藥品」说明删除资产。魔力起爆劑从当前生活备料目标取消，但配方和三料证据保留。鐵錠采鐵礦石变体，不将鐵錠(礦石)视作同一配方。


## 製作四Tab

`python -m mm_assist capture ui-button --queue craft-tabs`采左栏每个图标＋完整栏名的选中青态／未选灰态：quick、process、make、alchemy对应 `tab_*_on.png`／`tab_*_off.png`，保存在 `knowledge/templates/craft_hub/`。不套右侧内容、不点六卡或进设施。


## 验证与受控基准

`benchmark perception --mode process-live`仅只读定位。process-auto／process-walk可能发送输入，只能按[TESTING](../../../docs/TESTING.md)的MM_LIVE_BENCHMARK门闩与租约执行；不得据本README授权投料／领取或自动重试。

历史2026-08-25三设施配方各3/3模板命中，记录当时对应视野定位；此后资产和当前业务验收见[STATUS](../../../docs/STATUS.md)。离线回归： `tests/test_process_sense.py`、`test_menu_button_crop.py`，登记后的新视野需同时回归旧视野与错页。
