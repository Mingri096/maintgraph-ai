from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
p = ROOT / "deploy" / "nexent" / "agents" / "orchestrator.md"
t = p.read_text(encoding="utf-8")
t += '''
【v3.7 平台 planning 模式下的三条补充（优先级最高）】
M. 当前平台以 planning 模式运行：需要工具时**直接发起工具调用（tool call）**，参数名照抄上面的契约；**禁止**输出 <code> 标签文本、Python 探针、``` 代码围栏或“我将调用……”的说明文字，否则该轮视为失败。
N. RUN 编号只能来自本轮 run_diagnosis 工具的真实返回；**未实际调用 run_diagnosis 的轮次，答案里禁止出现任何 RUN- 字样**（也不要把别的编号改写成 RUN-）。
O. 所有最终答案仍是四段：【结论】【依据】【建议动作】【不确定项】；只读问答也要四段。
'''
p.write_text(t, encoding="utf-8")
print("v3.7 patched", len(t))
