# 交付核对清单（设计说明书 → 实现 → 证据）

> 对应《机维智链_项目研发设计说明书_V1.2》第 4/6/7/9/10/13/14 章、附录 D/F。状态：✅ 已实现并可复现；🟡 已实现但需现场环境验收；⛔ 明确不在本仓库范围。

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
| 9 | MCP 工具（V1.1 基线 7 个 → V1.2 实际 10 个：6 只读 + 4 受控写） | ✅ | `mcp-server/server.py`（stdio / SSE 双传输） | 平台 `/api/tool/list` 实测 10 个工具（id 69–79）；`scripts/e2e_local.py` 内 `smoke_mcp_sse` 对 7 个基线工具全部 PASS |
| 10 | Nexent 接入：MCP 注册 + 5 Agent + 5 Skill + 8 问验收 | ✅ | `deploy/nexent/`（mcp 配置、agents、skills、PLATFORM_DEPLOY.md） | 2026-12-09 部署 Nexent v2.9.1 并完成 8/8 有答复（`deploy/nexent/evidence/platform/acceptance_platform.{md,json}`）；**平台页面截图待补** |
| 11 | 容器化部署（API + MCP + 前端） | 🟡 | `knowledge-service/Dockerfile`、`mcp-server/Dockerfile`、`deploy/docker-compose.nexent.yml` | 静态校验（端口/健康检查/依赖）PASS；本机现已有 Docker（Docker Desktop 29.2.1 + WSL2），API/MCP 当前以宿主机进程运行，compose 未实跑 |
| 12 | 评测中心：10 条合成集指标 | ✅ | `evaluation/`、`POST /api/v1/evaluation/runs` | `evaluation/reports/eval_20261208_001243.json`：Recall@5 0.9 / Top-1 0.5 / Top-3 0.9 / 证据支持 1.0 / 拒答 1.0 / P50 179 ms / P95 313 ms |
| 13 | 一键本地启动与端到端自测 | ✅ | `start.bat`、`deploy/scripts/dev_servers.py`、`scripts/e2e_local.py` | `.venv/Scripts/python.exe -X utf8 scripts/e2e_local.py` → 两套冒烟 rc=0 |
| 14 | 外部知识导出（JSONL + manifest） | ✅ | `knowledge-service/scripts/export_kb.py` | `exports/knowledge_base.jsonl`（42 行）+ `manifest.json`（6 文档，kv-0.1.0） |
| 15 | 登录/RBAC、Spring Boot 业务后端、Neo4j、真实设备资料 | ⛔/🟡 | 设计说明书写明为后续阶段 | README §7/§8 如实列出；本仓库不伪造 |
| 16 | 初赛交付材料包 | 🟡 | `docs/submission/`（README 索引 + 智能体配置说明/JSON + 知识库与 MCP + 数据说明 + 评测记录 + 自查表 + 一页纸 + 作品信息表草稿）；根目录 `LICENSE`（MIT）；设计说明书 V1.2；GitHub 仓库已 **Public**（2026-12-15） | 待补：平台截图/录屏、官方《作品信息收集表》模板 |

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

1. ~~`docker compose -f deploy/docker-compose.nexent.yml up --build`~~（已改为官方 Nexent Docker 部署 + 宿主机 API/MCP 进程，见 `deploy/nexent/PLATFORM_DEPLOY.md`）；compose 方案仍保留为可选容器化路径；
2. ~~Nexent 注册 MCP SSE，确认 7 工具可见~~ → 已完成：`mcp_id=1`，实测 10 个工具（id 69–79）；
3. ~~上传 5 个 Agent 与 5 个 Skill，完成 8 条对话~~ → 已完成，验收存档在 `deploy/nexent/evidence/platform/`；**平台页面截图/录屏仍需补**；
4. 复测 v3.8 提示词的整改效果（Q6 证据引用、Q8 拒答、Q5 重复 RUN）；
5. 扫描件 OCR、真实设备数据接入作为下一迭代（README §8）。

## 初赛材料（docs/submission/）

| 文件 | 说明 |
| --- | --- |
| `README.md` | 材料索引与清单 |
| `01_智能体配置说明.md` | 5 Agent / 5 Skill / 10 工具 / 提示词 v3.8 与复现步骤 |
| `agent_config_export.json` | 平台实配导出（agents=5、tools=10、skills=5，含 tool_id 映射） |
| `02_知识库与MCP说明.md` | 知识库来源与结构、四通道检索、10 工具契约、注册命令 |
| `03_数据说明.md` | 全合成数据声明、数据字典、评测集与限制 |
| `04_评测记录.md` | 平台 8 问验收 + 合成集指标 + 目标对照 + 已知缺陷 |
| `05_初赛材料自查表.md` | 材料清单与提交前检查项 |
| `06_一页纸项目简介.md` / `07_作品信息收集表_草稿.md` | 简介与收集表占位 |
| `机维智链_项目研发设计说明书_V1.2.docx` | 设计说明书实施验证修订版（附录 F 实施现状与验收记录） |
