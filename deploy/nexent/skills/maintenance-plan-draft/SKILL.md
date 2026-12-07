---
name: maintenance-plan-draft
description: 由诊断结论生成维修工单草稿：步骤、备件、工具、工时、验收标准与安全交底；写入仅 draft，需人工审批。
version: 1.0.0
tools: [search_manual_evidence, search_repair_cases, query_equipment_graph, create_work_order_draft]
applies_to: [maintenance-planner]
---

# 维修工单草稿

## 输入
- 诊断报告（含候选原因排序与证据定位）或用户直接需求
- 设备 ID（默认 EQ-CK6150）、优先级（P1 停机/P2 24h/P3 计划）

## 生成步骤
1. 复核诊断证据；缺证据的步骤不得写成“确定拆检”。
2. 查手册：`search_manual_evidence("主轴 轴承 拆装 力矩 润滑脂 保养周期")`；查备件：`search_manual_evidence("备件 6205 密封圈")` + `query_equipment_graph` 的 HAS_PART 边；查历史耗时：`search_repair_cases`。
3. 按“安全交底 → 准备 → 拆卸 → 检查 → 更换/修复 → 复装 → 试车验收 → 记录”排列步骤。
4. 备件表：名称｜型号/规格｜数量｜依据（表格行/图谱边）。无依据 → “待确认（审批前采购核实）”。
5. 验收标准可测量：温升 ≤75℃（示例）、振动 ≤4.5mm/s、试切件尺寸公差、保压 10min 无泄漏。
6. 若非诊断 run_id 驱动，先输出草稿文本；有 run_id 时调用 `create_work_order_draft(run_id, rank)`。
7. 声明草稿状态，提示审批路径（Web 工单审批页，maintenance.lead）。

## 输出模板
```
【工单草稿】WO-xxx（draft）
设备：CK-6150｜优先级：P1｜建议停机：2h｜关联诊断：RUN-xxxx
安全交底：断电挂牌、泄压、防烫、PPE、废油回收
步骤：
 1) 停机断电…（确认项）
 2) 拆防护罩…（工具）
 …
备件：SKF 6205-2Z ×2（备件目录 第3-8行）；润滑脂 LG-2 ×1（手册 表6-3）
工具/耗材：…
工时：2人×2h
验收：温升≤75℃｜振动≤4.5mm/s｜试切件合格
回退：若拆检发现轴颈拉伤 → 升级为大修工单并补充备件
【审批提示】草稿未生效，待 maintenance.lead 审批
```

## 质量清单
- [ ] 每个备件有依据或“待确认”
- [ ] 安全交底覆盖本次全部能量源
- [ ] 验收标准可测量、可复现
- [ ] 工单状态只写 draft
- [ ] 引用 locator 便于审批复核

## 错误处理
- 无 run_id：输出草稿并说明写库所需参数。
- 备件无库存字段：提示“库存需在审批前由库管确认”，不得编造库存量。
- 手册与案例步骤冲突：并列列出，标注“以手册为准，案例供参考”。
