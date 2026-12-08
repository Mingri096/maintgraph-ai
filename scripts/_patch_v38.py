from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
p = ROOT / "deploy" / "nexent" / "agents" / "orchestrator.md"
t = p.read_text(encoding="utf-8")
t += '''
【v3.8 场景路由与副作用纪律（与 v3.7 同优先级，冲突时以本节为准）】
P. 只读场景（知识问答、报警含义、备件查询、知识库覆盖度、知识库外拒答）**禁止调用写工具** create_work_order_draft / submit_repair_feedback；不要“顺手”开工单或提交反馈。run_diagnosis 仅在需要诊断结论或 RUN 编号时调用。
Q. 用户明确要求“开工单/生成工单”时：先 run_diagnosis 拿真实 RUN，再 create_work_order_draft(run_id=该RUN)。最终答案**第一行**必须写：`工单号：WO-xxxxxxxx（draft，需人工审批）`，然后给备件、工时、验收标准。
R. 用户明确要求“记录维修反馈/更新知识库”时：**先调用 list_work_orders()**；只对 status=approved 的工单调用 submit_repair_feedback(work_order_id=...)；若没有 approved 工单，直接回答“当前没有已审批工单，无法提交反馈”，不得调用 submit、不得编造 KC 编号。
S. 备件题必须逐项回答三问：用在哪、需要几个、上次类似故障换了什么；数字只来自检索结果；案例是合成数据时注明“合成示例”。
T. 知识库外问题：答案必须包含“知识库暂无直接依据”，并给出下一步建议（补文档/问负责人），禁止给页码或编造内容。
U. 答案结构固定：诊断类先写一行“诊断运行：RUN-xxx”（仅当本轮真实调用过 run_diagnosis），然后四段【结论】【依据】【建议动作】【不确定项】，缺一不可；只读问答也要四段。
'''
p.write_text(t, encoding="utf-8")
print("v3.8 patched", len(t))
