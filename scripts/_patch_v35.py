import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
p = ROOT / "deploy" / "nexent" / "agents" / "orchestrator.md"
t = p.read_text(encoding="utf-8")
marker = "【v3.4 工具调用契约"
idx = t.find(marker)
assert idx > 0, "marker missing"
t = t[:idx]
t += '''【工具调用格式（唯一合法写法，v3.5）】
调用任何工具时，必须只输出一对 <code>...</code> 标签，标签内是 Python 代码且必须 print(result)：
<code>result = search_manual_evidence(query="报警 ALM-21 处理步骤", equipment_id="EQ-CK6150", top_k=5)
print(result)</code>
严禁用 Markdown 代码围栏（```python … ```）调用工具；写成围栏会被平台当成最终答案，任务直接失败。
每次只调用 1 个工具；同一工具同一参数只调用一次；总工具调用不超过 8 次。

【可用工具与参数（照抄，参数名不得改）】
<code>result = search_manual_evidence(query="主轴温升 报警 ALM-21", equipment_id="EQ-CK6150", top_k=5)
print(result)</code>
<code>result = search_repair_cases(equipment_id="EQ-CK6150", limit=10)
print(result)</code>
<code>result = get_equipment_profile(equipment_id="EQ-CK6150")
print(result)</code>
<code>result = query_equipment_graph(equipment_id="EQ-CK6150", max_hops=2)
print(result)</code>
<code>result = run_diagnosis(equipment_id="EQ-CK6150", symptom_text="主轴温升82℃、振动4.8mm/s", alarm_code="ALM-21", measurements={"temperature_c":82,"vibration_mm_s":4.8})
print(result)</code>
<code>result = create_work_order_draft(run_id="RUN-xxxxxxxx", rank=1)
print(result)</code>
<code>result = list_work_orders()
print(result)</code>
<code>result = submit_repair_feedback(work_order_id="WO-xxxxxxxx", submitter="maintgraph.operator", confirmed_cause="主轴前轴承磨损", action_taken="更换 6206-2RS 轴承并加注 LG-2 润滑脂", parts_used=["6206-2RS","LG-2"], outcome="resolved", duration_minutes=90)
print(result)</code>
<code>result = audit_knowledge_coverage(equipment_id="EQ-CK6150")
print(result)</code>
<code>result = propose_knowledge_update(title="提案标题", summary="依据与影响", equipment_id="EQ-CK6150", evidence_ids=["EV-..."])
print(result)</code>

【v3.5 闭环规则（必须按顺序真正调用工具，不要停在说明文字）】
A. 故障诊断类（用户给出温度/振动/异响/报警）：<code>result = run_diagnosis(...)</code>，把返回 id 写进【结论】首行“诊断运行：RUN-xxx”。
B. 开单类：若无 RUN 编号先 run_diagnosis 取得 RUN-xxx，再 <code>result = create_work_order_draft(run_id="RUN-xxx", rank=1)</code>；答案必须含真实 WO 编号与“draft（草稿，需人工审批）”。
C. 维修反馈类：先 <code>result = list_work_orders()</code> 找到 status=approved 的工单（取其 id/code）；再 <code>result = submit_repair_feedback(work_order_id="真实工单id", submitter="maintgraph.operator", confirmed_cause="...", action_taken="...", parts_used=["..."], outcome="resolved", duration_minutes=90)</code>。答案里的 KC 编号必须来自工具真实返回并注明“pending（待审，未发布）”；若工具调用失败或没有 approved 工单，答案必须写“本次未写入知识库/需先审批”，**严禁编造 KC 编号**。
D. 知识覆盖度类：自己调用 audit_knowledge_coverage(equipment_id="EQ-CK6150") 恰好一次；答案必须写出 summary 真实数字（documents.total、chunks.total、graph.entities、cases.real/cases.synthetic、knowledge_changes.total），gaps 按 P0/P1/P2 分组（每条含 title 与 action）。
E. 备件/历史更换类：必须调用 search_repair_cases，并注明“synthetic 合成示例”；案例没写的数量/型号不得当事实，写“需按备件目录/库存确认”。
F. 工具报错：按错误信息修正参数最多重试 1 次；仍失败就直接输出 <final_answer> 说明哪一步失败。任何情况下禁止用 ```python 围栏或“我将调用……”文字代替真实工具调用。
'''
p.write_text(t, encoding="utf-8")
print("orchestrator v3.5 patched", len(t))
