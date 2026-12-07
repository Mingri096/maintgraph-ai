# 交付核对清单（设计说明书 → 实现 → 证据）

> 对应《机维智链_项目研发设计说明书_V1.1》第 4/6/7/9/10/13/14 章与附录 D。状态：✅ 已实现并可复现；🟡 已实现但需现场环境验收；⛔ 明确不在本仓库范围。

| # | 设计说明书要求 | 状态 | 实现位置 | 复现/证据 |
| --- | --- | --- | --- | --- |
| 1 | 多模态资料入库（PDF/Word/Excel/CSV/文本/图片） | ✅ | `knowledge-service/app/parsers/`、`POST /api/v1/assets/upload` | `scripts/build_kb.py --reset` → 6 文档 / 42 切片；页面「知识资产」详情 |
| 2 | 解析质量与人工核验（扫描件/无文本标记，人工放行） | ✅ | `quality.coverage`、`needs_review`、`POST /api/v1/assets/{id}/review` | API 响应 `quality/warnings`；前端「核验通过/退回」 |
| 3 | 切片带出处（页码/小节/工作表行） | ✅ | `document_chunk.locator_json`、`evidence` 锚点 | 诊断报告、MCP `search_manual_evidence` 返回 `locator` |
| 4 | 知识图谱（设备-部件-症状-故障模式-原因-措施） | ✅ | `graph.py`、`entity/relation` 表、BFS 2 跳 | 页面「知识图谱」；`GET /api/v1/graph/equipment/EQ-CK6150` |
| 5 | 四通道检索 + 加权融合 + 重排 | ✅ | `retrieval.py`（BM25/FTS5 + 字符 bigram 向量占位 + 案例 + 图谱，50 重排） | `POST /api/v1/search`；评测 Recall@5 0.9 |
| 6 | 证据驱动诊断、Top-3、反证/缺失信息、拒答 | ✅ | `diagnosis.py`、`llm.py`（DeepSeek 可选，失败降级模板） | 页面「故障诊断/报告」；评测 10 条含 1 条拒答 |
| 7 | 工单草稿 → 人工审批 → 反馈 → pending 知识变更 → 审核发布 → 版本+1/回滚点 | ✅ | `workorders.py`、`knowledge_change` 表、`SUPERSEDES` | 页面 6→7 步演示；`docs/DEMO.md` |
| 8 | 安全边界：读自由、写必确认、不控制设备、危险参数需资质 | ✅ | Agent 定义 `deploy/nexent/agents/*`、系统提示、Agent 系统提示与安全约束 | `deploy/nexent/acceptance.md` 第 7 条 |
| 9 | MCP 7 工具（4 只读 + 3 受控写） | ✅ | `mcp-server/server.py`（stdio / SSE 双传输） | `scripts/e2e_local.py` 内 `smoke_mcp_sse`：7/7 工具、检索与图谱调用 PASS |
| 10 | Nexent 接入：MCP 注册 + 5 Agent + 5 Skill + 验收 | 🟡 | `deploy/nexent/`（mcp 配置、agents、skills、acceptance.md） | `verify_nexent_package.py` → PASS；`scripts/acceptance_local.py` 本机 8/8 通过（`deploy/nexent/evidence/local/`）；Nexent 平台内截图待部署后补 |
| 11 | 容器化部署（API + MCP + 前端） | 🟡 | `knowledge-service/Dockerfile`、`mcp-server/Dockerfile`、`deploy/docker-compose.nexent.yml` | 静态校验（端口/健康检查/依赖）PASS；本机无 Docker，未实跑 |
| 12 | 评测中心：10 条合成集指标 | ✅ | `evaluation/`、`POST /api/v1/evaluation/runs` | `evaluation/reports/eval_20261208_001243.json`：Recall@5 0.9 / Top-1 0.5 / Top-3 0.9 / 证据支持 1.0 / 拒答 1.0 / P50 179 ms / P95 313 ms |
| 13 | 一键本地启动与端到端自测 | ✅ | `start.bat`、`deploy/scripts/dev_servers.py`、`scripts/e2e_local.py` | `.venv/Scripts/python.exe -X utf8 scripts/e2e_local.py` → 两套冒烟 rc=0 |
| 14 | 外部知识导出（JSONL + manifest） | ✅ | `knowledge-service/scripts/export_kb.py` | `exports/knowledge_base.jsonl`（42 行）+ `manifest.json`（6 文档，kv-0.1.0） |
| 15 | 登录/RBAC、Spring Boot 业务后端、Neo4j、真实设备资料 | ⛔/🟡 | 设计说明书写明为后续阶段 | README §7/§8 如实列出；本仓库不伪造 |

## 本机已执行的验收命令

```bash
# 1) 重建知识库（PDF/Word/Excel/CSV/图片全格式）
.venv/Scripts/python.exe -X utf8 knowledge-service/scripts/build_kb.py --reset

# 2) 端到端：拉起 API + MCP(SSE)，跑 API 冒烟 11 项 + MCP 7 工具冒烟
.venv/Scripts/python.exe -X utf8 scripts/e2e_local.py

# 3) Nexent 部署包离线校验（工具目录/Agent/Skill/Compose/验收清单/导出）
.venv/Scripts/python.exe -X utf8 knowledge-service/scripts/verify_nexent_package.py

# 3.1) 本机服务级 8 条验收（诊断/报警/润滑/备件/工单/反馈/覆盖度/拒答；用数据库副本，不污染演示库）
.venv/Scripts/python.exe -X utf8 scripts/acceptance_local.py

# 4) 导出外部知识
.venv/Scripts/python.exe -X utf8 knowledge-service/scripts/export_kb.py

# 5) 前端类型检查与构建
cd frontend && node node_modules/vue-tsc/bin/vue-tsc.js --noEmit && npm run build
```

## 现场（Nexent + Docker）待办

1. `docker compose -f deploy/docker-compose.nexent.yml up --build`，确认两个容器健康；
2. Nexent 注册 MCP SSE（`deploy/nexent/mcp/maintgraph_sse.json`），确认 7 工具可见；
3. 上传 5 个 Agent 与 5 个 Skill，按 `deploy/nexent/acceptance.md` 完成 8 条对话并保存截图到 `deploy/nexent/evidence/`（本机已用 `scripts/acceptance_local.py` 验证同一批问题的数据/行为契约，见 `deploy/nexent/evidence/local/acceptance_local.md`）；
4. 扫描件 OCR、真实设备数据接入作为下一迭代（README §8）。
