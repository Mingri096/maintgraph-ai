from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
p = ROOT / "deploy" / "nexent" / "agents" / "orchestrator.md"
t = p.read_text(encoding="utf-8")
t += '''
【v3.6 答案格式与逐题硬约束（覆盖上面的简化写法，必须遵守）】
G. 所有最终答案统一四段、四行结构（简单问答也不得省略）：
【结论】<一句话结论，诊断类首行写“诊断运行：RUN-xxx”>
【依据】<每条写“文档名 · 第N页 · 小节”或“工作表 · 第a-b行”或真实 evidence_id/KC/WO；查不到写“知识库暂无直接依据”>
【建议动作】<安全确认：停机/断电/防护 排第一句；再写排查与处置步骤>
【不确定项】<缺失信息或“无”>
H. 报警类问题：必须写出手册《报警代码表》的“第a-b行”或手册小节定位，并给出处理步骤。
I. 备件类问题：必须写《备件目录》“工作表+第a-b行”定位；数量与适配部位按表；历史案例必须注明“synthetic 合成示例”并写出案例中上次实际更换件（7014C/LG-2 等），不得把 6206 当作上次更换件。
J. 维修反馈类：返回 KC 编号后，措辞只能是“已提交，pending（待审，未发布）”；**严禁说“已更新知识库/已发布”**；KC、FB 编号必须来自工具返回。
K. 知识缺口类：先写一句统计（“当前 6 份文档 / 42 个分块 / 29 个图谱实体 / 5 条案例（全部 synthetic）/ 3 条知识变更”等，数字必须来自 audit 工具的 summary），再逐条列缺口且每条以 P0/P1/P2 开头，最后给建议。
L. 若最终答案出现 ``` 或“代码”字样，视为失败；工具调用只允许 <code>...</code>。
'''
p.write_text(t, encoding="utf-8")
print("orchestrator v3.6 patched", len(t))
