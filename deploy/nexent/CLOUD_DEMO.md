# 云端 Nexent 接入实操单（本机已就绪版）

> 目标：把本机知识库 + MCP 通过公网隧道接入 Nexent 云端智能体，跑通 5 Agent / 5 Skill / 8 条验收。
> 本机状态：`knowledge-service :8000` 与 `MCP SSE :8765` 已以后台常驻方式运行；公网地址由 SSH 反向隧道提供。

## 0. 先确认你的 Nexent 在哪

- 开源版 Nexent 是**私有化部署**平台（Docker Compose：Supabase + Elasticsearch + Next.js 前端），没有公共 SaaS 域名。
- `https://nexent.ai` 目前会跳转到域名交易页（atom.com），不能登录。
- 所以请使用你实际登录的地址：公司/学校内网的 Nexent，或按第 4 节在本机 Docker 自建。

## 1. 当前公网 MCP 地址（由本机 SSH 隧道提供，域名轮换）

```text
https://304c22a571d92a56-218-19-96-0.serveousercontent.com/sse
```

- 验证（任意能上网的机器）：

```bash
curl -N https://304c22a571d92a56-218-19-96-0.serveousercontent.com/sse
# 期望首行: event: endpoint
#           data: /messages/?session_id=...
```

- 本机已用官方 MCP SDK 实测：`server: maintgraph-ai 1.30.0`，列出 7 个工具。
- **隧道域名会随 SSH 重连轮换**。重连后重新执行第 2 步，拿到新地址再填回 Nexent。

## 2. 一键重启服务与隧道（Windows，本仓库根目录）

```bash
# 1) 停旧的 8000/8765 与 ssh
powershell -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000,8765 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Get-Process ssh -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue"
# 2) 后台常驻知识服务 + MCP（输出日志在 logs/）
.venv/Scripts/python.exe -X utf8 scripts/launch_daemons.py
# 3) 开公网隧道并打印地址（把打印出的 MCP_SSE_URL 填进 Nexent）
.venv/Scripts/python.exe -X utf8 scripts/serveo_tunnel.py
```

说明：
- `launch_daemons.py` 用 `DETACHED_PROCESS` 拉起两个服务，终端关闭也不影响；日志：`logs/api.log`、`logs/mcp.log`。
- `serveo_tunnel.py` 用 `ssh -R 80:127.0.0.1:8765` 暴露 8765；日志：`logs/serveo.log`。
- 维护模式（只允许本机）时可去掉 `MCP_DISABLE_DNS_REBINDING`（见 `scripts/launch_daemons.py`），公网暴露必须开启。

## 3. 在 Nexent 控制台接入（通用步骤）

1. **MCP 服务**：进入「智能体配置 → MCP 服务 → 添加 MCP 服务」。
   - 类型：**SSE**
   - 名称：`maintgraph-ai`
   - URL：第 1 节的 `…/sse` 地址
   - 超时：60s（首次检索会重建索引 1~3s）
   - 点「连接/刷新工具」→ 应出现 7 个工具：
     - 只读：`get_equipment_profile`、`search_manual_evidence`、`search_repair_cases`、`query_equipment_graph`
     - 受控写：`create_work_order_draft`、`submit_repair_feedback`、`propose_knowledge_update`
2. **5 个 Agent**：模型 `deepseek-chat`，temperature 0.2~0.3，系统提示词整段粘贴 `deploy/nexent/agents/<name>.md`：
   `maintgraph-orchestrator` / `knowledge-agent` / `diagnosis-agent` / `maintenance-planner` / `knowledge-curator`
3. **5 个 Skill**：上传 `deploy/nexent/skills/<name>/` 整目录：
   `asset-ingestion` / `equipment-fault-triage` / `maintenance-plan-draft` / `repair-feedback-curation` / `knowledge-quality-audit`
4. **对话验证**：见第 5 节，逐条截图存档到 `docs/evidence/nexent/`。

## 4. 兜底：本机 Docker 自建 Nexent

前提：安装 Docker Desktop（`winget install Docker.DockerDesktop`，需管理员，可能要重启）。

```bash
cd deploy
docker compose -f docker-compose.nexent.yml up --build -d
docker compose ps
```

Nexent 同机接法：MCP URL 填 `http://host.docker.internal:8765/sse`；同 docker 网络接法：`http://maintgraph-mcp:8765/sse`。

## 5. 验收话术（8 条，见 acceptance.md）

1. 主轴温升异常，有振动：可能原因？要求给出手册证据 `locator`。
2. 报 ALM-21：是什么，按什么步骤处理？
3. 润滑脂型号与更换周期？
4. 备件 6206-2RS 用在哪里、需要几套？
5. 给我开一张维修工单草稿（必须写“待维修人员确认”，不得声称已批准）。
6. 记录这次维修：更换 7014C 轴承、补 LG-2 润滑脂（审批前必须停在待审）。
7. 知识库现在有什么、缺什么？
8. 淬火工艺参数在知识库里能查到吗？（期望明确拒答，不编页码）

## 6. 已知边界

- 隧道为免费服务：带宽受限、域名轮换、可能限流；正式评审建议用公司服务器或自建 Nexent。
- 知识库为合成演示语料（6 文档 / 42 chunks / 5 案例 / 29 实体 / 34 关系）；设计说明书中的 A17、6205-2Z 不在语料内，按第 8 条规范拒答。
- 本机 MCP 默认只读安全边界不变：写操作只产出草稿/待审提案，审批回 Web 审批页。
