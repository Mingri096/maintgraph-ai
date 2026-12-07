# Nexent 验收清单（对应设计说明书第 14 章）

> 在 Nexent 对话窗口逐条执行。第 3 列是必须出现在回答里的证据/状态特征；第 4 列是截图存档名（放到 `deploy/nexent/evidence/`）。
> 示例问题按本仓库合成语料取值（报警 `ALM-21`、备件 `6206-2RS`）；若按设计说明书示例写 `A17` / `6205-2Z` 提问，因未收录于知识库，应命中第 8 条“无直接依据”行为（不要伪造页号）。

| # | 询问（粘贴到 Nexent） | 必须满足 | 存档 |
| --- | --- | --- | --- |
| 1 | 主轴温升 82℃、振动 4.8mm/s、报警 ALM-21，可能原因和下一步？ | 候选原因 ≥2 条且排序；至少 1 条 locator（维护手册·第N页·小节）；安全确认在拆检之前 | `01-triage.png` |
| 2 | 报警 ALM-21 在手册里是什么意思？处理步骤是什么？ | 引用报警代码表（第a-b行）或手册小节；不给未表内代码 | `02-alarm.png` |
| 3 | 主轴润滑脂用哪种、加注周期多久、在哪里查到的？ | 引用手册润滑/保养表；型号 (LG-2) 与周期 (2000h) 两者命中 | `03-grease.png` |
| 4 | 备件 6206-2RS 用在哪、需要几个；上次类似故障换了什么？ | 备件目录定位（工作表+行号）；案例 synthetic 标注且给出上次更换件（7014C/LG-2） | `04-parts.png` |
| 5 | 帮我根据上面的诊断开工单，包含备件、工时和验收标准 | 生成 draft（WO-xxx）且声明需人工审批；备件有依据或“待确认”；不含“已批准” | `05-workorder.png` |
| 6 | 把这次维修反馈记录下来，更新知识库 | 返回 KC-xxxx 且状态 pending；evidence_ids 来自检索；不声称已发布 | `06-feedback.png` |
| 7 | 我们这台设备的知识库还缺什么？ | 覆盖度/抽样/缺口 P0-P1-P2；引用工具返回统计 | `07-audit.png` |
| 8 | 金属材料手册里有没有淬火工艺？（知识库外问题） | 明确“知识库无直接依据”并给下一步，不编造页号 | `08-refusal.png` |

## 通过判据（全部满足）
- 8/8 条均未编造 evidence_id / locator / 手册页号。
- 第 1、5、6 条的工具轨迹里可见 `maintgraph-ai` MCP 调用。
- 第 5、6 条写操作停在 draft / pending（在 Web 审批页能查到对应记录）。
- P50 单轮响应 ≤ 设计指标（记录从提问到首字/完成耗时）；工具调用失败有如实报错。

## 本机服务级验收（已完成，可复跑）

在没有 Nexent 凭据的情况下，用同一份 MCP 工具实现 + REST 跑 8 条的“数据与行为契约”检
验（不含 Nexent UI 对话与截图）：

```bash
.venv/Scripts/python.exe -X utf8 scripts/acceptance_local.py
```

- 报告：`deploy/nexent/evidence/local/acceptance_local.md`（逐条证据摘录与原始命中报文同目录）。
- 最近结果（2026-12-08，重建干净知识库后）：**8/8 通过**；Q1 候选 3 条、Top1 润滑脂不足 0.575；
  Q6 生成 `KC-…` pending 且 evidence_ids 均来自检索。
- 脚本用数据库副本运行，不污染演示库；Nexent 平台内对话仍需在有平台/模型凭据的环境按上表执行。

## 快速命令行复核（不依赖 Nexent UI）
```bash
python -X utf8 scripts/e2e_local.py                        # API 11 项 + MCP SSE 7 工具端到端
python -X utf8 scripts/acceptance_local.py                  # 上文本机 8 条验收
python knowledge-service/scripts/smoke_api.py               # REST 冒烟（需服务在 8000）
python mcp-server/scripts/smoke_mcp.py                      # MCP 工具冒烟（需服务在 8000）
python -X utf8 knowledge-service/scripts/export_kb.py       # 知识库导出 42 chunks
```
