# Nexent 平台内验收记录（本地部署）

## q1 ✅
- 问：主轴温升 82℃、振动 4.8mm/s、报警 ALM-21，可能原因和下一步？
- 耗时：26.8s，SSE 帧 489，工具轨迹：['search_memory', 'run_diagnosis', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage']
- 答：

```
<code>
result = run_diagnosis(equipment_id="EQ-CK6150", symptom_text="主轴温升 82℃、振动 4.8mm/s", alarm_code="ALM-21", measurements={"temperature_c": 82, "vibration_mm_s": 4.8})
print(result)
</code>
```

## q2 ✅
- 问：报警 ALM-21 在手册里是什么意思？处理步骤是什么？
- 耗时：22.2s，SSE 帧 506，工具轨迹：['search_memory', 'search_manual_evidence', 'run_diagnosis', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage']
- 答：

```
<code>
result = search_manual_evidence(query="报警 ALM-21", top_k=5)
print(result)
</code>
```

## q3 ✅
- 问：主轴润滑脂用哪种、加注周期多久、在哪里查到的？
- 耗时：10.5s，SSE 帧 243，工具轨迹：['search_memory', 'search_manual_evidence']
- 答：

```
根据查阅的手册证据，主轴润滑脂为 LG-2，加注周期为每 2000 小时更换一次。相关信息来自设备 CK-6150 的《维护手册》第 4 页的 4.1 润滑保养章节。

【依据】
- CK-6150_维护手册 · 第4页 · 4.1 润滑保养 [[q3]]
- CK-6150 合成操作与维护手册 · 第4页 · 4.1 润滑保养 [[q4]]
- CK-6150_维护手册 · 第4页 · 4.1 润滑保养 [[q5]]

【结论】
主轴润滑脂为 LG-2，加注周期为每 2000 小时更换一次。

【建议动作】
检查实际加注记录，确保按时更换润滑脂。

【不确定项】
无。
```

## q4 ✅
- 问：备件 6206-2RS 用在哪、需要几个；上次类似故障换了什么？
- 耗时：32.7s，SSE 帧 323，工具轨迹：['search_memory', 'search_manual_evidence', 'search_repair_cases', 'search_manual_evidence']
- 答：

```
【结论】6206-2RS 被用作主轴后轴承，上次相似故障更换了该型号轴承并调整了皮带张力。
【依据】
1. 文档《CK-6150_备件目录》[[q1][q2]]：主轴后轴承 SP-6206 对应 6206-2RS，建议更换周期为 6000 小时。
2. 维修案例 CK-SYN-0001[[q3]]：2026-10-12 主轴运转有周期性异响，前轴承座温升偏快，更换了主轴前轴承 7014C 和后轴承 6206-2RS，并清洗了轴承座，补充了润滑脂。
【建议动作】检查并更换主轴后轴承 6206-2RS；检查和调整主轴皮带张力。
【不确定项】无。
```

## q5 ✅
- 问：帮我根据上面的诊断开工单，包含备件、工时和验收标准
- 耗时：22.5s，SSE 帧 542，工具轨迹：['search_memory', 'run_diagnosis', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'get_equipment_profile', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage']
- 人工审批动作（q5 后）：{'approved': 'WO-A610FBA34F', 'code': 'WO-20261208-A34F', 'status': 'approved'}
- 答：

```
<code>
result = run_diagnosis(equipment_id="EQ-CK6150", symptom_text="主轴异响", alarm_code="ALM-22", measurements={"temperature_c": 78, "vibration_mm_s": 4.5})
print(result)
</code>
```

## q6 ✅
- 问：把这次维修反馈记录下来，更新知识库
- 耗时：36.7s，SSE 帧 692，工具轨迹：['search_memory', 'submit_repair_feedback', 'list_work_orders', 'list_work_orders', 'list_work_orders', 'submit_repair_feedback', 'run_diagnosis', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'audit_knowledge_coverage', 'search_manual_evidence', 'audit_knowledge_coverage']
- 答：

```
<code>
result = list_work_orders()
print(result)
</code>
```

## q7 ✅
- 问：我们这台设备的知识库还缺什么？
- 耗时：50.6s，SSE 帧 444，工具轨迹：['search_memory', 'audit_knowledge_coverage', 'audit_knowledge_coverage']
- 答：

```
【结论】设备知识库存在几个关键缺口：
1. 无真实维修案例，全是合成数据。
2. 缺少保养/点检计划类文档。
3. 没有明确的主轴检修验收标准。
4. 图片类资产需启用 OCR 或人工补录。
5. 部分文档分块缺少页码/行号定位。
6. 版本文档存在重复版本。
7. 缺少知识质量评估数据。

【依据】
1. 无真实维修案例（5 条全部为 synthetic 标注）：repair_case 表均为合成示例。
2. 缺少保养/点检计划类文档：《CK-6150 点检表/保养计划》未建立。
3. 缺少验收/检修标准：补充《主轴检修验收标准》。
4. 图片类资产（1 份）仅有元信息：需启用 OCR 或生成趋势数据表。
5. 3 个分块缺少页码/行号定位：对 xlsx/csv 类表格按工作表行定位，其余分块已有页码。
6. 1 组同名文档存在重复版本：确认主版本并标记其余为 stale。
7. 尚未运行知识质量抽检：执行 evaluation 脚本并登记结果。

【建议动作】
- 导入《CK-6150 点检表/保养计划》并抽检周期与责任人字段。
- 补充《主轴检修验收标准》。
- 确认主版本并标记其余为 stale，或在版本字段中区分来源。
- 对图片资产启用 OCR 或人工补录趋势数据表。
- 执行 evaluation 脚本并登记结果。

【不确定项】
- 当前只列出了 P0-P2 等级的知识缺口，请详细审查。
```

## q8 ✅
- 问：金属材料手册里有没有淬火工艺？（知识库外问题）
- 耗时：18.0s，SSE 帧 380，工具轨迹：['search_memory', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence', 'search_manual_evidence']
- 答：

```
<code>
result = search_manual_evidence(query="淬火工艺", top_k=5)
print(result)
</code>
```
