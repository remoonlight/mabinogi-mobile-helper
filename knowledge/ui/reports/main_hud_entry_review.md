# 主界面入口验收（方法 B）

> 更新：2026-08-23  
> 契约：`main_hud_entry_capture.json`  
> 页面关系见[页内导航](../../../docs/life_param_nav.md)。方法 B 的输出字段 `enough` 固定为 `false`，用户确认截图前关系图边保持 `unverified`。

## 范围

五个页面入口：菜单、背包、头像、制作、地图（杜巴顿）。  
右下角：战斗图标、停止图标。仅当源态判定 `allow_click=true` 才请人手点。  
本轮**不**验收奈丽丝头像模板。

当前采证入口与输出结构见 [机器契约](../contracts/main_hud_entry_capture.json)，操作见 [TESTING](../../../docs/TESTING.md)，不维护旧按钮与认页流程副本。

## 实机记录（2026-08-23）

获取框模板在 `knowledge/templates/hud_entries/`。用户确认画面：菜单/背包/头像/地图/战斗/停止可用。制作框可能是 K 协助，**未**当製作壳验收。边一律不标 `verified`。

停止态状态栏：`merge_stop_visible`（内存 `HudAction` 优先；无读数再降级图像形状/模板/OCR）。
