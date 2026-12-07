# 机维智链 × Nexent 部署手册（V1.1 设计说明书第 9 章落地）

> 本目录是可直接导入/粘贴的 **Agent + Skill + MCP 部署资产**，配套 `deploy/docker-compose.nexent.yml`。
> 离线自检：`python knowledge-service/scripts/verify_nexent_package.py`（本仓库根目录的 venv 即可运行）。

## 0. 组件关系

```
Nexent 智能体（5 个 Agent）
   ├─ 技能（5 个 SKILL.md，本地技能目录）
   └─ MCP 服务「maintgraph-ai」（SSE，7 个工具）
          └─ knowledge-service (FastAPI, :8000)  ← 多模态知识库 SQLite + 四通道检索
             ├─ 导入合成文档：PDF / DOCX / XLSX / CSV / PNG（42 chunks，6 文档）
             └─ 图数据库：设备-部件-故障模式-备件（29 实体 / 34 关系）
```

**边界**：MCP 只暴露只读 4 个 + 受控写 3 个（草稿/待审提案/反馈），审批动作必须回到 Web 审批页或人工，Agent 不直接发布知识。

## 1. 一键启动服务栈

Windows/macOS 安装 Docker Desktop 后：

```bash
cd deploy
docker compose -f docker-compose.nexent.yml up --build -d
# 等待约 30~60s（容器内会自动重建演示知识库：ensure_seed + 5 文件入库）
curl http://127.0.0.1:8000/api/v1/healthz          # {"code":0,...}
curl http://127.0.0.1:8000/api/v1/meta             # docs=6, chunks=42
```

MCP SSE 服务：`http://127.0.0.1:8765/sse`。若日志出现 `Uvicorn running on http://0.0.0.0:8765` 即成功。

### 网络两种接法

| 场景 | Nexent 中填写的 MCP URL |
| --- | --- |
| Nexent 与本栈同机（Windows/macOS Docker Desktop） | `http://host.docker.internal:8765/sse` |
| Nexent 容器与本栈同一 docker 网络（Linux 服务器推荐） | `http://maintgraph-mcp:8765/sse` |

同一网络的接法：

```bash
docker network create nexent-net 2>/dev/null || true
docker network connect nexent-net maintgraph-mcp
# 并在 Nexent 的 docker compose 中让 nexent 容器加入 nexent-net；或反向把本栈容器加入 Nexent 的网络
```

若宿主机 8765 不通，`deploy/nexent/mcp/maintgraph_sse.json` 里的 `url` 可同步替换。

## 2. 在 Nexent 控制台注册 MCP 服务

1. 进入「智能体配置 → MCP 服务 → 添加 MCP 服务」。
2. 类型选 **SSE**，名称 `maintgraph-ai`，URL 按上表填写，超时 60s。
3. 点「连接/刷新工具」，应列出 7 个工具：
   - 只读：`get_equipment_profile`、`search_manual_evidence`、`search_repair_cases`、`query_equipment_graph`
   - 受控写：`create_work_order_draft`、`submit_repair_feedback`、`propose_knowledge_update`
4. 若列表为空：确认 knowledge-service 健康（MCP 服务启动时会依赖），并在 Nexent 容器内 `curl -N http://host.docker.internal:8765/sse` 验证网络。
5. 备选文件：`mcp/maintgraph_sse.json`（SSE 配置）、`mcp/maintgraph_stdio.json`（宿主机 stdio 直连）。

## 3. 创建 5 个 Agent

模型建议 `deepseek-chat`，temperature 0.2~0.3。每个 Agent 的完整「系统提示词」见 `agents/*.md`，直接整段粘贴到 Nexent 智能体的「提示词/System Prompt」；工具白名单与技能按各文件头部「权限矩阵」勾选。

| Agent | 职责 | 必选 MCP 工具 | 技能 |
| --- | --- | --- | --- |
| `maintgraph-orchestrator` | 总控与路由，判断只读问答/诊断/工单/反馈/知识治理 | 全部 7 个（全量但写操作须二次确认） | 无（技能由子 Agent 承担） |
| `knowledge-agent` | 设备档案、手册证据、案例、图谱问答，必须带证据定位 | 4 个只读工具 | asset-ingestion（检索侧） |
| `diagnosis-agent` | 现象+报警+测量值 → 候选原因排序与验证步骤 | 只读 4 个 + 知识服务诊断内联 | equipment-fault-triage |
| `maintenance-planner` | 由诊断报告生成工单草稿、备件与安全交底 | 只读 + `create_work_order_draft` | maintenance-plan-draft |
| `knowledge-curator` | 维修反馈 → 待审知识变更提案；质量与缺口审计 | 只读 + `submit_repair_feedback` + `propose_knowledge_update` | repair-feedback-curation、knowledge-quality-audit |

## 4. 上传 5 个 Skill

Nexent「智能体 → 技能 → 本地技能/上传」选择 `skills/<skill-name>/` 整个目录即可，读到的 `SKILL.md` 使用 YAML front matter（附录 B 约定）：

- `asset-ingestion` — 多模态资料入库与检索定位（PDF/DOCX/XLSX/CSV/PNG）
- `equipment-fault-triage` — 故障分诊与候选原因排序
- `maintenance-plan-draft` — 工单草稿、备件与安全交底
- `repair-feedback-curation` — 维修反馈转待审知识变更
- `knowledge-quality-audit` — 知识库质量巡检与缺口报告

## 5. 验收（对应设计说明书 14 章）

按 `acceptance.md` 逐步执行 6 条验收查询，每条必须：命中 ≥1 条证据且带 `locator`（文档·页码/表行）、无证据则明确拒答、写操作全部停在草稿/待审状态。把 Nexent 的对话截图与 MCP 调用轨迹（每步工具名+返回 JSON）存档到 `docs/evidence/nexent/`（材料清单 B 类）。

## 6. 常见问题

| 现象 | 处理 |
| --- | --- |
| MCP 工具列表 0 个 | 先 `curl :8000/api/v1/healthz`；检查 SSE 地址协议（必须 `/sse` 结尾）；Nexent 容器内访问 `host.docker.internal` 需 Linux 加 `extra_hosts: host.docker.internal:host-gateway` |
| `MAINTGRAPH_API` 404 | mcp-server 容器内应访问 `http://knowledge-service:8000`（compose 已配置）；宿主机模式用 `127.0.0.1:8000` |
| 工具超时 | 首次检索会重建索引（约 1~3s），把 Nexent MCP 超时提到 60s |
| 文档未入库 | 容器启动日志应含 `知识库共 6 个有效文档`；否则 `docker compose ... logs knowledge-service` 查看 build_kb 报错 |
