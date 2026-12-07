---
name: repair-feedback-curation
description: 维修反馈结构化沉淀：一致性核查、证据绑定、生成待审知识变更（不直接发布）。
version: 1.0.0
tools: [search_manual_evidence, search_repair_cases, submit_repair_feedback, propose_knowledge_update]
applies_to: [knowledge-curator]
---

# 维修反馈沉淀

## 输入字段
工单 ID、提交人、确认原因、处置动作、更换备件、结果（已修复/待观察/复发）、耗时、原始现象、证据引用。

## 流程
1. **要素校验**：缺“确认原因/处置动作/证据引用”时，先标“原因未证实”，不得自动生成确定因果。
2. **一致性核查**：
   - `search_manual_evidence(确认原因关键词)`：是否与手册判据冲突？
   - `search_repair_cases(同现象)`：是否已有同类案例可合并？
   - 无证据支撑的新结论 → 降级为“观察记录”。
3. **生成变更提案**（字段：title、summary、equipment_id、evidence_ids、proposer）：
   - 新增判据（如“A17 + 振动 4.5 + 温升 8℃ → 停机拆检”）
   - 修订条目（手册某小节补充润滑脂型号/周期）
   - 合并案例（重复案例去重）
4. 调用 `submit_repair_feedback(work_order_id, submitter, confirmed_cause, action_taken, parts_used, outcome, duration_minutes, symptom_original, evidence_refs)`；返回 `{feedback_id, knowledge_change_id}`。
5. 声明：`已提交待审知识变更 KC-xxxx（pending），人工审核通过后才发布。`

## 输出模板
```
【反馈记录】FDB-xxxx｜工单 WO-xxxx｜结果：已修复
【一致性】与手册：一致（6.2 拆检判据）｜案例：与 CASE-04 相似度 0.8
【变更提案】KC-xxxx（pending）
  标题：主轴前轴承润滑不足 新增判据
  摘要：…影响：诊断候选排序规则
  证据：EV-xxxx、EV-yyyy
【状态】待 maintenance.lead 审核
```

## 质量清单
- [ ] 证据 ID 全部可回溯到检索结果
- [ ] 冲突未裁决时并列两种说法
- [ ] 未证实结论不升级为正式知识
- [ ] 只提案不发布；写工具返回后如实声明 pending
- [ ] 反馈与提案字段完整

## 错误处理
- 工单不存在/未审批：提示先完成审批再提交反馈。
- 证据 ID 不存在：停止提案，回到检索补齐，不得凑数。
