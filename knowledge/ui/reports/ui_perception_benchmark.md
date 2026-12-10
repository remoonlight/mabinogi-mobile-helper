# 繁体 UI 感知效率基准

历史实验：2026-08-23；OCR为合成帧比较，采图为当日窗口对照，下方名次与合格只描述该实验。当前通用auto优先取WGC请求后渲染的新帧，不可用时取PrintWindow；BitBlt仅显式选择，地图私有采图的auto仍取PrintWindow。当前实现见`platform/capture.py`与`platform/wgc.py`，实机覆盖见[STATUS](../../../docs/STATUS.md)。

## 工具状态

2026-12-07按已确认范围退役`benchmark perception`及图像／OCR候选比较、详情扫描、加工自动裁图和离线认页基准；对应的可选依赖组同时移除。下方保留历史实验数据。当前内存基准入口见[运行说明](../../../docs/RUNTIME.md)。

旧`pages-offline`读取`knowledge/captures/transitions/`真帧，OCR打桩只算模板；当时账本位于`logs/benchmarks/pages_*.json`。原始语料与历史账本保留。

## 排序规则

必须能**后台采集**（不依赖窗口在桌面最上层）。不合格的即使更快也排后面。合格后再按准确率、同分按 p95。

- 采图参考帧：PrintWindow。准确率 = 1 - MAE/255。后台合格 = PrintWindow 或 BitBlt，且准确率 ≥ 0.90、非黑帧。
- OCR：先整词全中率，再 p95。
- 未前台时 `grab_client_norm_box` 不再走 mss ROI。

## OCR（合成繁体，准确率 → 延迟）

| 名次 | 变体 | 准确率 | p95 ms |
|---|---|---|---|
| 1 | rapid_v5 + up2 | 1.00（5/5） | 221 |
| 2 | rapid_v5 + clahe | 1.00 | 240 |
| 3 | rapid_v5 + none | 1.00 | 748（含冷启动） |
| — | rapid_cht | 0.40（2/5） | 302 |
| — | rapid_legacy | 0.00 | 159–444 |

正式默认仍是 v5；up2 仅合成帧候选。

## 采图（2026-08-23，窗口未前台 1920×1440）

| 名次 | 后端 | 后台合格 | 准确率 vs PW | p95 ms |
|---|---|---|---|---|
| 1 | GDI BitBlt | 是 | 0.998 | 18 |
| 2 | PrintWindow | 是 | 1.000 | 36 |
| — | DXcam DXGI | 否 | 0.703 | 1 |
| — | MSS 全客户区 | 否 | 0.633 | 25 |
| — | MSS ROI | 否 | 0（尺寸不可比） | 9 |

未前台时 DXcam/MSS 截到的不是游戏画面。

当前 OCR 默认 v5，up2 结果为空时可回退 CLAHE，调用者可显式选择 cht。DXcam 约 3 ms 的历史样本来自前台窗口。
