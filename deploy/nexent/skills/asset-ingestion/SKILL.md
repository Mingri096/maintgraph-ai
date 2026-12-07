---
name: asset-ingestion
description: 多模态设备资料入库、切片定位与检索验收（PDF/DOCX/XLSX/CSV/PNG）；确保每条回答能回溯到文档页码、小节或表格行。
version: 1.0.0
tools: [get_equipment_profile, search_manual_evidence, query_equipment_graph]
applies_to: [knowledge-agent, orchestrator]
---

# 设备资料入库与检索定位

## 适用场景
- 用户问“手册里怎么规定”“这个报警什么意思”“备件型号是什么”。
- 新资料需要入库（Nexent 侧不直接写库；由 knowledge-service 的解析/入库 API 完成，Agent 只做检索与定位核对）。

## 支持的资料类型与解析器
| 类型 | 解析器 | 定位信息 |
| --- | --- | --- |
| PDF | pdf-native | 页码、小节标题 |
| DOCX | python-docx | 页码（显式分页符）、小节 |
| XLSX | openpyxl | 工作表、表头行、数据行号 |
| CSV | python-csv | 行区间、表头 |
| TXT/MD | text-native | 行号、章节 |
| PNG/JPG | pil-meta | 图表说明（Description/Title/Caption） |
| 扫描 PDF | 现状：无 OCR，入库时 `needs_review=true`，须提示人工补录 | — |

## 检索步骤
1. 先 `get_equipment_profile` 确认设备与关联文档清单（型号/编号/位置）。
2. `search_manual_evidence` 首轮查询：`现象 + 部位 + 参数/报警`（如“主轴 温升 润滑脂 LG-2”）。
3. 结果不足时二轮拆词（部件词 / 故障词 / 手册动作词），最多两轮。
4. 表格型问题优先按“工作表+行号”定位；图片型问题引用其说明字段。
5. 输出证据包（evidence_id + locator + 原文摘录 ≤120 字），再给结论。

## 输出模板
```
【证据包】
[EV-xxxx] 文档标题 · 第N页 · 小节 —— 原文摘录
[EV-yyyy] 工作表「备件目录」第3-8行 —— SKF 6205-2Z ×2
【结论】…
【定位复述】请按上述 locator 复核原文
```

## 质量清单
- [ ] 结论每条都有 locator / evidence_id
- [ ] 表格定位到行区间，图片引用说明字段
- [ ] 未命中时说明已检索关键词与缺失资料类型
- [ ] 扫描件/无图层 PDF 标注 needs_review，不伪装成已解析
- [ ] 合成数据标注 synthetic

## 错误处理
- 检索服务 5xx/超时：报告错误码，建议重试一次或改用案例/图谱通道。
- 设备 ID 不存在：列出可用设备（当前演示为 EQ-CK6150 / CK-6150）。
- 资料版本冲突：并列引用两版，标注“需人工确认生效版本”。
