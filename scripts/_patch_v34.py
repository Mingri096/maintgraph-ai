import io, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 1) orchestrator prompt: loosen tool-call budget + append contract/closed-loop rules
p = ROOT / "deploy" / "nexent" / "agents" / "orchestrator.md"
t = p.read_text(encoding="utf-8")
t = t.replace("总工具调用不超过 3 次。", "总工具调用不超过 8 次。")
t += '''
【v3.4 工具调用契约（参数名必须照抄，禁止用 Python 探针猜字段，禁止写普通 ``` 代码块调用）】
- search_manual_evidence(query="主轴温升 报警 ALM-21", equipment_id="EQ-CK6150", top_k=5)
- search_repair_cases(equipment_id="EQ-CK6150", limit=10)
- get_equipment_profile(equipment_id="EQ-CK6150")
- query_equipment_graph(equipment_id="EQ-CK6150", max_hops=2)
- run_diagnosis(equipment_id="EQ-CK6150", symptom_text="主轴温升82℃、振动4.8mm/s", alarm_code="ALM-21", measurements={"temperature_c":82,"vibration_mm_s":4.8})
- create_work_order_draft(run_id="RUN-xxxxxxxx", rank=1)
- list_work_orders()
- submit_repair_feedback(work_order_id="WO-xxxxxxxx", submitter="maintgraph.operator", confirmed_cause="...", action_taken="...", parts_used=["6206-2RS"], outcome="resolved", duration_minutes=90)
- audit_knowledge_coverage(equipment_id="EQ-CK6150")
- propose_knowledge_update(title="...", summary="...", equipment_id="EQ-CK6150", evidence_ids=["EV-..."])

【v3.4 闭环规则（在这些场景必须按顺序执行，不要停在说明文字）】
A. 故障诊断类（给出温度/振动/报警）：<code>result = run_diagnosis(...)</code>，并把返回 id 写进【结论】首行“诊断运行：RUN-xxx”。
B. 开单类（用户说“开工单/开草稿”）：若本对话还没有 RUN 编号，先 run_diagnosis 取得 RUN-xxx，再 <code>result = create_work_order_draft(run_id="RUN-xxx", rank=1)</code>；答案必须含真实 WO 编号与“draft（草稿，需人工审批）”。
C. 维修反馈类（用户说“记录反馈/更新知识库”）：第一步 list_work_orders() 找到 status=approved 的工单；第二步 submit_repair_feedback(work_order_id=该工单id, submitter="maintgraph.operator", confirmed_cause=..., action_taken=..., parts_used=[...], outcome="resolved", duration_minutes=90)；答案必须含返回的 KC 编号并注明“pending（待审，未发布）”。没有 approved 工单就说明“需先在审批页批准工单”，不得假装已记录。
D. 知识覆盖度类（用户问“知识库还缺什么”）：自己调用 audit_knowledge_coverage(equipment_id="EQ-CK6150") 恰好一次，答案必须写出 summary 里的真实数字：documents.total、chunks.total、graph.entities、cases.real/cases.synthetic、knowledge_changes.total，并把 gaps 按 P0/P1/P2 列出（每条含 title 与 action）。
E. 备件/历史更换类：必须调用 search_repair_cases，并注明案例“synthetic 合成示例”；案例里没写的数量、型号不得当成事实，写“需按备件目录/库存确认”。
F. 工具返回错误时：按错误信息修正参数最多重试 1 次；仍失败就直接输出 <final_answer> 说明哪一步失败，禁止输出普通 ```python 代码块充当答案。
'''
p.write_text(t, encoding="utf-8")
print("orchestrator patched", len(t))

# 2) curator prompt: exact feedback contract
p = ROOT / "deploy" / "nexent" / "agents" / "knowledge-curator.md"
t = p.read_text(encoding="utf-8")
t += '''
【v3.4 反馈提交契约（参数名必须照抄）】
- 先 list_work_orders() 找 status=approved 的工单；再：
  submit_repair_feedback(work_order_id="WO-xxxxxxxx", submitter="maintgraph.operator", confirmed_cause="主轴前轴承磨损", action_taken="更换 6206-2RS 轴承并加注 LG-2 润滑脂", parts_used=["6206-2RS","LG-2"], outcome="resolved", duration_minutes=90)
- 必须把工具返回的 KC 编号写进答案，并注明“pending（待审，未发布）”；工具报错就如实说明失败原因，不得编造 KC。
'''
p.write_text(t, encoding="utf-8")
print("curator patched", len(t))

# 3) MCP audit tool: return compact summary
p = ROOT / "mcp-server" / "server.py"
t = p.read_text(encoding="utf-8")
old = '''    data = _call("GET", "/api/v1/knowledge/coverage" + (f"?equipment_id={equipment_id}" if equipment_id else ""))
    return data'''
new = '''    d = _call("GET", "/api/v1/knowledge/coverage" + (f"?equipment_id={equipment_id}" if equipment_id else "")) or {}
    keep = {k: d.get(k) for k in ("documents", "chunks", "graph", "cases", "knowledge_changes")}
    gaps = [{"priority": g.get("priority"), "title": g.get("title"), "action": g.get("action")}
            for g in (d.get("gaps") or [])]
    return {"summary": keep, "gaps": gaps, "checked_at": d.get("checked_at")}'''
assert old in t, "audit tool body not found"
t = t.replace(old, new)
p.write_text(t, encoding="utf-8")
print("mcp audit compacted")

# 4) update script: max steps + version note
p = ROOT / "scripts" / "nexent_update_agents.py"
t = p.read_text(encoding="utf-8")
t = t.replace('NOTE = "机维智链 %s 提示词修订 v3.2（定位/开单/反馈/覆盖度）"',
              'NOTE = "机维智链 %s 提示词修订 v3.4（工具调用契约与闭环）"')
t = t.replace('''MAX_STEPS = {
    "knowledge_agent": 8,
    "diagnosis_agent": 8,
    "maintenance_planner": 8,
    "knowledge_curator": 8,
    "maintgraph_orchestrator": 12,
}''', '''MAX_STEPS = {
    "knowledge_agent": 20,
    "diagnosis_agent": 20,
    "maintenance_planner": 20,
    "knowledge_curator": 20,
    "maintgraph_orchestrator": 40,
}''')
t = t.replace('{"version_name": "v3.2.0", "release_note": NOTE % name}',
              '{"version_name": "v3.4.0", "release_note": NOTE % name}')
p.write_text(t, encoding="utf-8")
print("updater patched")
