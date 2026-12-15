# 知识库与 MCP 说明（机维智链 MaintGraph AI · 初赛）

> 覆盖：知识库来源与结构、解析/切片/证据定位、检索算法、10 个 MCP 工具契约、注册与复现方式。
> 代码位置：`knowledge-service/`（知识服务）、`mcp-server/`（MCP 工具服务）、`data/synthetic/`（合成资料）。

## 1. 知识库来源（全部为合成演示数据）

| 文档 | 类型 | 内容 | 解析器 |
| --- | --- | --- | --- |
| `data/synthetic/manual_ck6150.txt` | 纯文本 | CK-6150 数控车床操作与维护手册（基线） | `text_parser` |
| `data/synthetic/docs/CK-6150_维护手册.docx` | Word | 完整维护手册（章节/表格） | `docx_parser` |
| `data/synthetic/docs/CK-6150_维护手册.pdf` | PDF | 同手册 PDF 版（页级定位） | `pdf_parser` |
| `data/synthetic/docs/CK-6150_备件目录.xlsx` | Excel | 备件编号/名称/适用部位/数量 | `xlsx_parser`（保留工作表/行号） |
| `data/synthetic/docs/CK-6150_报警代码表.csv` | CSV | 报警代码、含义、处理步骤 | `csv_parser`（保留行号） |
| `data/synthetic/docs/主轴温升趋势示意.png` | 图片 | 温升趋势示意图（无文字，入库存根 + 待人工核验） | `image_parser`（OCR 占位） |

另：`data/synthetic/repair_cases.json`（5 条合成维修案例）、`data/synthetic/ontology_seed.json`（本体种子：设备-部件-症状-故障模式-原因-措施与关系）。

**规模（演示库 `data/maintgraph.db` 当前实测）**：设备 1 台（`EQ-CK6150`）、资产文档 6 份、文档切片 42 个、证据 47 条、实体 29 个、关系 34 条、维修案例 5 条、知识变更 6 条、工单 11 条（含演示过程产生的 draft/approved）、维修反馈 6 条。

> 所有合成数据在文件名/案例 ID 中带 `SYN` 标记；指标只在合成集上测量，**不代表真实设备准确率**（详见《数据说明》）。

## 2. 解析—切片—证据定位

- 解析器统一输出 `ParsedDocument{sections[Block{text,kind,page_no}]}`；Word/PDF/Excel/CSV/图片分别保留：章节标题+页码、工作表名+行号、CSV 行号、图片存根。
- 入库层生成：`asset_document`（文档元数据、`needs_review`/`review_status`）→ `document_chunk`（切片正文 + `locator_json`：页码/小节/工作表行/字符偏移）→ `evidence`（可被检索、可被诊断引用的证据锚点）。
- 人工核验：`POST /api/v1/assets/{asset_id}/review`（核验通过/退回），扫描件与无文本图片默认待核验。
- 重建索引：`POST /api/v1/assets/rebuild-index`；一键重建：`.venv\Scripts\python.exe -X utf8 knowledge-service\scripts\build_kb.py --reset`。

## 3. 检索算法（四通道混合 + 加权融合 + 重排）

`knowledge-service/app/services/retrieval.py`：

```
S = 0.40*norm(vec) + 0.25*norm(bm25) + 0.20*norm(case) + 0.15*norm(graph) - 0.10*stale
```

- **向量通道**：字符 bigram 词频余弦（离线、无外网 embedding，占位实现）；
- **BM25 通道**：SQLite FTS5（`chunk_fts`）；
- **案例通道**：症状/原因/措施/工况与历史维修案例相似度；
- **图谱通道**：实体/关系 2 跳邻域打分；
- 融合后取 top_k（默认 50 → 重排返回 top_k 结果），每条命中带 `evidence_id`、文档标题、`locator`、相关度分。
- 接口：`POST /api/v1/search`；MCP 封装：`search_manual_evidence`、`search_repair_cases`、`query_equipment_graph`。
- 本地评测（10 条合成查询）：Recall@5 0.9、Top-3 0.9、证据支持率 1.0、P95 312.9 ms（详见《评测记录》）。

## 4. MCP 工具服务

- 服务：`mcp-server/server.py`（Python MCP SDK，支持 **stdio** 与 **SSE** 双传输）。
- SSE 地址：`http://host.docker.internal:8765/sse`（容器内访问宿主机）；stdio 配置见 `deploy/nexent/mcp/maintgraph_stdio.json`。
- 鉴权边界：MCP 服务通过 `MAINTGRAPH_API=http://127.0.0.1:8000` 调用知识服务 REST，统一信封 `{code,message,request_id,data,page}`；不暴露 SQL/Shell/任意 URL 抓取等通用能力。

### 4.1 工具清单（10 个：6 只读 + 4 受控写）

| 工具名 | 类型 | 功能 | 关键参数 | 安全约束 |
| --- | --- | --- | --- | --- |
| `get_equipment_profile` | 只读 | 设备档案（参数、部件、保养要点） | `equipment_id`（如 `EQ-CK6150`） | 无写操作 |
| `search_manual_evidence` | 只读 | 四通道融合检索手册/证据片段 | `query`、`equipment_id?`、`top_k=5` | 返回 `locator`（页码/小节/行号） |
| `search_repair_cases` | 只读 | 检索历史维修案例 | `equipment_id?`、`limit=10` | 合成案例均标注 synthetic |
| `query_equipment_graph` | 只读 | 设备知识图谱邻域 | `equipment_id`、`max_hops=2` | 最多 3 跳 |
| `list_work_orders` | 只读 | 列出工单（draft/approved） | — | 反馈前先查 approved 工单 |
| `audit_knowledge_coverage` | 只读 | 覆盖度审计 + P0–P2 缺口 | `equipment_id?` | 返回摘要（不返回全量文档） |
| `create_work_order_draft` | 受控写 | 由诊断报告生成工单草稿 | `run_id`、`rank=1`、`created_by` | 仅创建 `draft`，必须人工审批 |
| `submit_repair_feedback` | 受控写 | 维修反馈 → 待审知识变更 | `work_order_id`、`submitter`，可选原因/动作/备件/结果/耗时/证据 | 只写待审区，不直接改正式区 |
| `propose_knowledge_update` | 受控写 | 知识更新提案 → pending 队列 | `title`、`summary`、`equipment_id?`、`evidence_ids?` | 人工审核后才发布并产生新知识版本 |
| `run_diagnosis` | 受控写（生成运行记录） | 运行故障诊断，生成 `RUN-xxxxxxxx` | `equipment_id`、`symptom_text`、`alarm_code?`、`measurements?`、上下文三项 | 供开单引用；不控制设备 |

> 平台工具 ID：69–75（首批 7 个）、77–79（调优阶段新增 3 个），映射见 `docs/submission/agent_config_export.json` 的 `tool_id_map`。

### 4.2 典型调用链（演示闭环）

`search_manual_evidence`（带页码证据）→ `run_diagnosis`（生成 RUN + 候选原因）→ `create_work_order_draft`（工单草稿，需审批）→ `POST /api/v1/work-orders/{id}/approve`（人工审批）→ `list_work_orders` → `submit_repair_feedback`（反馈入待审知识变更）→ `propose_knowledge_update`（提案）→ 人工审核发布 → 知识版本 +1。

### 4.3 在 Nexent 平台注册（复现）

```bash
# 1) 先确认 MCP SSE 可达（宿主机）
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/sse

# 2) 平台登记 MCP（需先登录拿 token）
curl -X POST http://127.0.0.1:5013/api/mcp/add \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"name":"maintgraph-ai","server_url":"http://host.docker.internal:8765/sse","source":"local","enabled":true}'

# 3) 触发工具扫描入库
curl http://127.0.0.1:5013/api/tool/scan_tool -H "Authorization: Bearer $TOKEN"
curl http://127.0.0.1:5013/api/tool/list -H "Authorization: Bearer $TOKEN"
```

已验证：`mcp_id=1`，`GET /api/tool/list` 可见 10 个工具（source=mcp, usage=maintgraph-ai）。

## 5. 知识更新闭环（治理）

- 反馈写入 `repair_feedback` + `knowledge_change(status=pending)`，并记录 `audit_log`；
- 人工审核：`POST /api/v1/knowledge-changes/{id}/approve` → 发布后产生新知识版本（`SUPERSEDES` 关系，可回滚）；
- 覆盖度审计：`GET /api/v1/knowledge/coverage?equipment_id=EQ-CK6150`，输出文档/切片/图谱/案例/变更统计与 P0–P2 缺口（MCP 封装为 `audit_knowledge_coverage`）。

## 6. 已知限制

- OCR 为占位实现：图片类资料仅入库为存根 + 待人工核验，未接 OCR 引擎；
- 向量通道为字符 n-gram 占位，未接真实 embedding 模型（离线可复现优先）；
- 知识库仅 1 台合成设备 6 份文档，属演示规模；真实资料接入后需重建索引与评测；
- 平台内知识库页面截图待补（需平台运行）。
