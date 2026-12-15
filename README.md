# 机维智链 MaintGraph AI

> 面向设备维修场景的**可追溯知识图谱 + 证据驱动诊断 + 人工审核知识治理**系统。
> 华为 ICT 大赛（创新赛道 · 赛题三）概念验证仓库 —— 当前为**合成演示数据 MVP**。

**一句话**：把手册、案例、故障记录变成“带出处的知识”，让诊断结论的每条依据都能点回原文，让知识更新必须经过人工审核并可回滚。

⚠️ **诚实声明**：本仓库全部数据为合成/演示数据（文件名、案例 ID 均带 `SYN` 标记）。指标只在合成集上测量，**不代表真实设备准确率**。系统不控制设备，诊断结果仅供持证人员参考，不替代规程。

📦 **初赛提交版本**：`submission-20261215`（2026-12-15）。配套材料包见 [`docs/submission/`](docs/submission/README.md)（智能体配置、知识库/MCP、数据说明、评测记录、自查表、一页纸）；根目录 `LICENSE`（MIT），仓库已设为 Public。

---

## 1. 一键启动（Windows）

前置：Python 3.12、Node.js 20+（本机已验证 Python 3.12.14 / Node 22/24）。

```bat
:: 首次：安装 Python 依赖
.venv\Scripts\python.exe -m pip install -r requirements.txt

:: 首次：构建知识库（6 份合成资料 → 42 个切片，含 PDF/Word/Excel/CSV/图片）
.venv\Scripts\python.exe -X utf8 knowledge-service\scripts\build_kb.py --reset

:: 首次：安装前端依赖（npm 缓存必须放仓库内，避免系统目录权限问题）
cd frontend
set npm_config_cache=%CD%\.npmcache
npm install --ignore-scripts
cd ..

:: 启动（后台常驻，自动等就绪）
start.bat
```

浏览器打开 **http://127.0.0.1:5173** 。停止：`stop.bat`。

手动方式：

```bat
.venv\Scripts\python.exe -X utf8 deploy\scripts\dev_servers.py start
.venv\Scripts\python.exe -X utf8 deploy\scripts\dev_servers.py status
.venv\Scripts\python.exe -X utf8 deploy\scripts\dev_servers.py stop
```

知识服务 API 文档：<http://127.0.0.1:8000/docs>。

> 演示数据在首次启动时自动写入 `data/maintgraph.db`（幂等种子）。重置数据：停止服务后删除 `data/maintgraph.db` 再启动。

---

## 2. 演示流程（约 3 分钟）

详见 [`docs/DEMO.md`](docs/DEMO.md)。核心 9 步：

| # | 页面 | 动作 | 你会看到 |
|---|------|------|----------|
| 1 | 工作台 | 打开 | 设备/文档/切片/实体统计、知识版本 |
| 2 | 知识资产 | 上传手册（可复用内置） | 切片与证据记录数、indexed 状态 |
| 3 | 知识图谱 | 选 CK-6150，2 跳 | 设备—部件—症状—故障模式—原因—措施 |
| 4 | 故障诊断 | 点“示例：主轴异响”并提交 | 输入带报警号与测量值 |
| 5 | 诊断报告 | 查看 Top-3 | 评分明细、**每条证据可回溯到 手册·页码·小节**、缺失信息、下一步检查、拒答 banner |
| 6 | 诊断报告 | 对 #1 生成工单草稿 | 草稿单号 + 待审批 |
| 7 | 维修工单 | 审批 + 回填反馈 | 生成 pending 知识变更 |
| 8 | 知识治理 | 审核通过 | 新案例发布、知识版本 +1、旧版本留作回滚点 |
| 9 | 评测中心 | 运行评测 | 合成集指标（Recall@5 / Top-1 / Top-3 / 证据支持率 / 拒答率 / P50/P95） |

---

## 3. 架构

```
Vue 3 + TS + Vite (frontend, :5173)  ── /api 代理 ──►  FastAPI 知识服务 (knowledge-service, :8000)
                                                          │
                        ┌─────────────────────────────────┼──────────────────────────────┐
                        ▼                                 ▼                              ▼
              SQLite (FTS5 全文 + 实体/关系表)    四通道检索 + 加权 noisy-OR       DeepSeek API（可选）
              知识版本 / 审计日志 / 评测记录        向量·BM25·案例·图谱         失败自动降级为模板模式
```

- **检索**（设计说明书 8.2）：字符 bigram 向量占位（接口按真实 embedding 设计，后续换 bge-m3）+ FTS5 BM25 + 维修案例 + 图谱 2 跳；融合权重 `0.40/0.25/0.20/0.15 − 0.10×陈旧惩罚`，前 50 重排。
- **诊断**（8.4）：候选打分 `0.30×文本 + 0.25×案例 + 0.20×图谱 + 0.25×证据强度 − 0.30×风险惩罚`；症状→故障模式走 `INDICATES` 加权 noisy-OR；输出 Top-3 + 支持/反证/缺失信息 + 安全检查清单。
- **拒答**：输入明确缺少报警号/测量数据、或候选低于阈值时返回 `insufficient` 并说明缺什么，不硬给答案。
- **知识治理**（7.8）：反馈 → 规范化/冲突检测 → pending 变更 → **人工审批** → 发布新案例 + 知识版本 +1 + `SUPERSEDES` 回滚点 + 重建索引；驳回留痕。
- **安全边界**（13）：读操作自由、写操作全部显式人工确认；不控制设备；不输出无出处的危险参数。

---

## 4. 目录

```
maintgraph-ai/
├── frontend/             Vue 3 + TS + Vite（9 个页面）
├── knowledge-service/    FastAPI + SQLite（app/services: retrieval/graph/ingest/diagnosis/workorders/evaluation）
│   ├── app/parsers/      多模态解析：pdf-native / python-docx / openpyxl / python-csv / text-native / pil-meta
│   ├── data/synthetic/   合成资料（txt/docx/pdf/xlsx/csv/png）与维修案例、本体种子
│   └── scripts/          build_kb.py（构建库）/ export_kb.py（导出 JSONL）/ smoke_api.py
├── mcp-server/           MCP 工具服务（7 个工具，见 §6）
├── ontology/             本体 schema / mappings / versions（设计说明书 7.2–7.4）
├── evaluation/           合成评测集、脚本、报告
├── deploy/               dev_servers.py（本地一键启停）、docker-compose.nexent.yml、nexent/（Nexent 注册包）
├── scripts/              e2e_local.py（一键拉起 API+MCP 并跑双冒烟）
├── exports/              knowledge_base.jsonl + manifest（外部消费）
├── data/samples-public/  可公开的脱敏样例位（当前为空，未使用真实资料）
└── docs/                 DEMO.md、API.md
```

---

## 5. 数据与接口

- 合成设备：`EQ-CK6150` / 数控车床 CK-6150（合成）。
- 语义资产：6 份多模态合成资料（PDF 手册 12 切片、Word 手册 12、Excel 备件目录 3、CSV 报警表 2、PNG 趋势图 1、TXT 手册 12）共 **42 个切片 / 47 条证据锚点**；5 条合成维修案例、29 个实体、34 条关系，4 类故障模式。
- 接口：统一信封 `{code,message,request_id,data,page}`；主要端点：
  `GET /api/v1/meta`、`GET/POST /api/v1/equipment`、`POST /api/v1/assets/upload`（多模态）、`GET /api/v1/assets/{id}`（质量/切分明细）、
  `GET /api/v1/assets/{id}/chunks`、`POST /api/v1/assets/{id}/review`（人工核验）、`POST /api/v1/assets/ingest`（路径批量入库）、
  `GET /api/v1/ingest/jobs/{id}`、`POST /api/v1/assets/rebuild-index`、
  `POST /api/v1/search`、`GET /api/v1/graph/equipment/{id}`、`POST /api/v1/diagnosis/runs`、`GET /api/v1/diagnosis/runs/{id}`、
  `POST /api/v1/work-orders/drafts`、`POST /api/v1/work-orders/{id}/approve`、`POST /api/v1/repair-feedback`、
  `POST /api/v1/knowledge-changes/{id}/approve`、`POST/GET /api/v1/evaluation/runs`。
- 合成集评测快照（2026-12-08 重跑）：Recall@5 **0.9**、Top-1 **0.5**、Top-3 **0.9**、证据支持率 **1.0**、拒答准确率 **1.0**、P50 ≈ 179 ms、P95 ≈ 313 ms（10 条样例，仅合成数据）。
- 完整接口说明：[docs/API.md](docs/API.md)（含 MCP 工具映射）；需求对照：[docs/DELIVERY_CHECKLIST.md](docs/DELIVERY_CHECKLIST.md)。

---

## 6. MCP 工具（Agent 接入）

`mcp-server/` 暴露 7 个工具（设计说明书 6.3）：只读 `get_equipment_profile`、`search_manual_evidence`、`search_repair_cases`、`query_equipment_graph`；受控写入 `create_work_order_draft`、`submit_repair_feedback`、`propose_knowledge_update`。

```bat
:: stdio 模式，供 Nexent / Claude Desktop / 任意 MCP 客户端连接
.venv\Scripts\python.exe mcp-server\server.py

:: 自测：直接调用 7 个工具（需知识服务已在 8000 运行）
.venv\Scripts\python.exe -X utf8 mcp-server\scripts\smoke_mcp.py
```

写类工具只产生**草稿 / 待审核知识变更**（`pending`），必须人工审批发布，不直接改正式区。

MCP 客户端配置示例（Claude Desktop 风格）：

```json
{
  "mcpServers": {
    "maintgraph-ai": {
      "command": "C:/path/to/maintgraph-ai/.venv/Scripts/python.exe",
      "args": ["C:/path/to/maintgraph-ai/mcp-server/server.py"],
      "env": { "MAINTGRAPH_API": "http://127.0.0.1:8000" }
    }
  }
}
```

---

## 6.1 Docker Compose 与 Nexent 接入

```bash
cd deploy && docker compose -f docker-compose.nexent.yml up --build
```

API <http://127.0.0.1:8000/api/v1/healthz>，MCP SSE <http://127.0.0.1:8765/sse>。Nexent 在宿主机/同网络时按 `deploy/nexent/README.md` 注册 MCP（`host.docker.internal` 或 `nexent-net`），再上传 5 个 Agent 定义与 5 个 Skill。

Nexent 注册包已静态校验通过（`scripts/verify_nexent_package.py`：7 工具、5 Agent、5 Skill、Compose 端口/环境变量、验收清单）。同时按 `deploy/nexent/acceptance.md` 完成**本机服务级 8 条验收**（`scripts/acceptance_local.py`，报告 `deploy/nexent/evidence/local/acceptance_local.md`，8/8 通过）。本机无 Docker / 无 Nexent 实例，容器与平台内 Agent 对话/截图未实测。

---

## 7. 已知限制（如实说明）

- 尚无真实设备资料：手册与案例均为合成，现场可用性未验证。
- 向量通道是字符 n-gram TF-IDF 占位，不是语义 embedding；中文同义改写召回有限。
- PDF/Word/Excel/CSV 为文本型解析；扫描版 PDF、照片类图片尚未接 OCR（当前以 `needs_review` 标记转人工核验）。PDF 单栏文本型；复杂版式表格按行重组。
- 暂未实现：Spring Boot/Java 业务后端、Neo4j、登录与 RBAC。
- Nexent 已于 2026-12-09 在本地 Docker（WSL2）**实际部署** v2.9.1（Ollama qwen2.5:7b-instruct），完成 5 Agent + 5 Skill + 10 个 MCP 工具注册与 8 问端到端验收（8/8 有答复；验收存档在 `deploy/nexent/evidence/platform/`）；平台页面截图仍待补。
- 图谱为 SQLite 实体/关系表 + BFS，规模上限约万级实体；生产应迁 Neo4j。
- 前端为演示级 UI，未做移动端适配与可访问性审计。

## 8. 下一步（与 T0–T10 计划一致）

1. 真实/脱敏资料授权后入库，验证版式差异与页码锚点；
2. 接入 OCR（PaddleOCR/云 OCR）补齐扫描件与现场照片；
3. bge-m3 向量通道替换字符 n-gram 占位，建评测基线对比；
4. Spring Boot 业务后端承接工单/权限，Python 保留知识服务；
5. Neo4j + pgvector 生产化与 Docker 实测；
6. Nexent 平台页面截图/录屏归档（部署与验收已完成），并复测 v3.8 提示词对 Q5/Q6/Q8 缺陷的整改效果；
7. 真实维修反馈回流，验证知识更新闭环与回滚。

## 9. 初赛提交材料（2026-12-15）

- 材料索引：`docs/submission/README.md`（智能体配置说明 + 导出 JSON、知识库与 MCP 说明、数据说明、评测记录、自查表、一页纸、作品信息收集表草稿）
- 设计说明书实施验证修订版：`docs/submission/机维智链_项目研发设计说明书_V1.2.docx`（新增附录 F：实施现状与验收记录）
- 开源许可：根目录 `LICENSE`（MIT）。GitHub 仓库已设为 **Public**（<https://github.com/Mingri096/maintgraph-ai>，2026-12-15 匿名访问验证 200）；AtomGit/GitCode 为同步镜像
- 数据合规：全部为合成演示数据（见 `docs/submission/03_数据说明.md`），真实设备资料需授权
