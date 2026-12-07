# 机维智链 MaintGraph AI · 知识服务 API

- Base URL：`http://127.0.0.1:8000`
- 所有接口统一信封：`{ "code": 0, "message": "ok", "request_id": "...", "data": ..., "page": null }`
- `code = 0` 表示成功；`4xx/5xx` 时 `code` 为 HTTP 状态码，`message` 为错误信息
- 请求头可选 `X-Request-Id`；响应头回传 `X-Request-Id`
- 幂等：上传资产按 SHA-256 去重；诊断可带 `Idempotency-Key`；反馈按 `工单 + 提交人` 幂等；知识变更按 `source_feedback_id` 去重

> 演示数据均为合成数据（设备、手册、案例均标注 synthetic），指标只在合成评测集上测量，不代表真实设备效果。

## 1. 系统

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/healthz` | 健康检查，返回 `{status, llm_enabled, db, version}` |
| GET | `/api/v1/meta` | 首页统计（设备/文档/片段/案例/实体/关系/诊断次数、知识版本） |

## 2. 设备与资产

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/equipment` | 设备列表（含文档数、案例数、最近诊断） |
| POST | `/api/v1/equipment` | 新建设备 `{code,name,model,manufacturer,location}` |
| GET | `/api/v1/equipment/{equipment_id}` | 设备详情 + 属性 + 文档 + 最近诊断 |
| GET | `/api/v1/assets` | 知识资产（文档）列表，含 `parser / page_count / quality.coverage / needs_review` |
| POST | `/api/v1/assets/upload` | multipart：`equipment_id, file, title`；支持 pdf/docx/xlsx/csv/txt/md/png/jpg |
| GET | `/api/v1/assets/{asset_id}` | 文档详情：解析器、质量（coverage/warnings/chunk_types）、切分明细 |
| GET | `/api/v1/assets/{asset_id}/chunks` | 切片分页（可带 `limit/offset/type`），含 locator 与审核状态 |
| POST | `/api/v1/assets/{asset_id}/review` | `{reviewer,approve,note}` 人工核验（通过/退回），写入审计 |
| POST | `/api/v1/assets/ingest` | `{equipment_id,paths[],version}` 按仓库路径批量入库，返回 `job_id` |
| GET | `/api/v1/ingest/jobs/{job_id}` | 入库任务进度（processed/created/failed） |
| POST | `/api/v1/assets/rebuild-index` | 重建 FTS5/向量索引，知识版本 +1 |
| GET | `/api/v1/assets/{asset_id}/status` | 解析状态与片段数（兼容旧前端） |

### 2.1 多模态解析与质量门

| 格式 | parser | 切片粒度 | locator |
| --- | --- | --- | --- |
| PDF | `pdf-native` | 页内小节段落块，≤1800 字符 | `page` + `heading` |
| Word | `python-docx` | 段落 + 小节标题 | `heading` |
| Excel | `openpyxl` | 每个工作表按“表头 + 每 5 行”切块 | `sheet/table_row_start/table_row_end` |
| CSV | `python-csv` | 按表头 + 每 5 行切块 | `table_row_start/table_row_end` |
| TXT/MD | `text-native` | 按小节 | `heading/line` |
| 图片 | `pil-meta` | 图表说明字段作为可检索文本 | `image/size` |

文本覆盖度 `coverage = 提取字符数 / 页面估算字符数`；PDF 无文本层、或图片仅元数据时标记 `needs_review=true`，`POST /review` 可放行或退回。

## 3. 检索

`POST /api/v1/search`

```json
{ "query": "主轴异响 振动明显增大", "equipment_id": "EQ-CK6150", "top_k": 5 }
```

返回 `results[]`：`evidence_id`、`chunk_id`、`doc_title`、`locator`（文档·页码·小节）、`snippet`、四通道分数与融合分。

## 4. 故障诊断

`POST /api/v1/diagnosis/runs`

```json
{
  "equipment_id": "EQ-CK6150",
  "symptom_text": "加工时主轴异响，转速 1500 r/min 以上振动明显增大",
  "alarm_code": "",
  "measurements": "",
  "operating_context": "连续加工 3 小时后出现",
  "operating_hours": "12000",
  "last_maintenance": "2026-08-01 更换润滑脂"
}
```

`GET /api/v1/diagnosis/runs` 列表；`GET /api/v1/diagnosis/runs/{run_id}` 报告。

报告结构（设计说明书 11-5）：

```json
{
  "run_id": "RUN-XXXXXXXX",
  "equipment": { "id": "EQ-CK6150", "code": "CK-6150", "name": "数控车床 CK-6150（合成）" },
  "input": { "...": "..." },
  "status": "sufficient | insufficient",
  "candidates": [{
    "rank": 1, "fault_mode": "主轴轴承磨损", "safety_level": "medium",
    "reasoning_summary": "...",
    "supporting_evidence_ids": [], "contradicting_evidence_ids": [],
    "missing_information": [], "next_checks": [],
    "score": 0.54, "scores_detail": { "sim_text": 0.87, "sim_case": 0.5, "graph_prox": 0.25, "evidence_strength": 1.0, "risk_penalty": 0.5 }
  }],
  "limitations": [], "next_checks": [], "safety_level": "medium",
  "refusal_reason": null,
  "agent_version": "...", "knowledge_version": "kv-0.1.2",
  "elapsed_ms": 137, "created_at": "...",
  "retrieval": { "top_evidence": [{ "evidence_id": "...", "chunk_id": "...", "locator": "...", "snippet": "..." }], "cases": [] }
}
```

证据不足时 `status = insufficient`，`candidates` 可为空，`refusal_reason` 给出原因与需要的补充信息（不猜测）。

## 5. 图谱

`GET /api/v1/graph/equipment/{equipment_id}?max_hops=2`（1–3 跳）

返回 `{equipment_id, max_hops, nodes:[{id,type,name,props,evidence_ids,hop}], edges:[{id,type,from,to,evidence_ids}]}`。

## 6. 工单与反馈

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/work-orders` | 工单列表 |
| GET | `/api/v1/work-orders/{order_id}` | 工单详情 |
| POST | `/api/v1/work-orders/drafts` | 从诊断候选生成草稿 `{run_id, rank, created_by}` |
| POST | `/api/v1/work-orders/{order_id}/approve` | 人工审批 `{approver}` |
| POST | `/api/v1/repair-feedback` | 提交反馈（自动生成待审知识变更） |

反馈字段：`work_order_id, submitter, confirmed_cause, action_taken, parts_used[], outcome, duration_minutes, symptom_original, evidence_refs[]`。自动生成的待审知识变更 payload 含 `feedback_id/equipment_id/work_order_id/symptom/confirmed_cause/action_taken/parts_used/outcome/duration_minutes/evidence_ids`（`evidence_ids` 即反馈引用证据，供审核追溯）。

## 7. 知识变更（版本治理）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/knowledge-changes` | 变更列表（pending/approved/rejected/published） |
| POST | `/api/v1/knowledge-changes` | 提交知识提案 `{title, summary, equipment_id, evidence_ids[], proposer}` |
| POST | `/api/v1/knowledge-changes/{change_id}/approve` | 人工审批 `{reviewer, approve, comment}` |

规则：反馈/提案一律先进入 pending；审批通过才发布，`SUPERSEDES` 旧知识并产生新知识版本（`kv-x.y.z`），驳回留痕不删除。

## 8. 评测

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/v1/evaluation/runs` | 评测历史 |
| POST | `/api/v1/evaluation/runs` | 跑合成评测集，返回 `{id,dataset,status,created_at,metrics}` |
| GET | `/api/v1/evaluation/runs/{run_id}` | 单次评测详情 |

指标：`recall_at_5`、`top1_accuracy`、`top3_accuracy`、`evidence_support_rate`、`refusal_accuracy`、`p50_ms`、`p95_ms`、`sample_count`（全部标注合成集测量）。

## 9. MCP 工具映射

| MCP 工具 | 对应 REST |
| --- | --- |
| `get_equipment_profile` | `GET /api/v1/equipment/{id}` |
| `search_manual_evidence` | `POST /api/v1/search` |
| `search_repair_cases` | `GET /api/v1/cases` |
| `query_equipment_graph` | `GET /api/v1/graph/equipment/{id}` |
| `create_work_order_draft` | `POST /api/v1/work-orders/drafts` |
| `submit_repair_feedback` | `POST /api/v1/repair-feedback` |
| `propose_knowledge_update` | `POST /api/v1/knowledge-changes` |

MCP 服务：`python mcp-server/server.py`（stdio）；环境变量 `MAINTGRAPH_API` 指向知识服务，`MCP_TRANSPORT` 可选 `streamable-http`/`sse`。
