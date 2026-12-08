# 机维智链 MaintGraph AI — 项目交接报告

> 交接日期：2026-12-08（会话结束时）
> 交接人：AI 助手（DeepSeek Harness / agent "lead"）
> 接手人：队友（建议先通读本文件，再按 §6 的 Checklist 操作）
> 代码仓库（本机）：`C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai`
> 远程仓库：GitHub `https://github.com/Mingri096/maintgraph-ai.git` / AtomGit `https://atomgit.com/Ming_Ri_L/maintgraph-ai.git`（本地 `main` 已推送到这两个远端，HEAD=`9dae9b8`）
> 本交接包内容：`README_交接总览.md`（本文件）+ `机维智链_项目交接报告.docx`（Word 版）+ `01_project/`（项目快照）+ `02_nexent_deploy/`（Nexent 部署资产）+ `03_platform/`（平台状态/数据库/证据）+ `04_docs/`（两份设计文档）+ `05_environment/`（环境快照）

---

## 0. 一句话结论

项目已从“半成品 MVP”推进到：**知识库与知识服务完整可用（本机 8/8 服务级验收通过）、Nexent 平台本机部署完成、5 Agent + 5 Skill + 10 个 MCP 工具已在平台注册并发布**；
**唯一未收尾的是“平台内问答的最终质量调优 + 验收截图 + 两份设计文档与实现的对齐更新”**，卡点在**本机 8GB 显存只能跑 7B/8B 小模型，弱模型在 Nexent 的 code-agent 框架下指令遵循不稳**（会输出代码模板、重复调工具）。Qwen3-8B 已下载好但还没切换。

---

## 1. 背景与目标

- 需求源头（用户提供的两份文档）：
  - `机维智链_项目研发设计说明书_V1.1.docx`（功能/架构/Skill/Agent/MCP/验收指标）
  - `机维智链_内部执行手册_V1.0.docx`（执行与交付规范）
- 项目：面向设备维修的**可追溯知识图谱 + 证据驱动诊断 + 人工审核知识治理**系统（华为 ICT 大赛 创新赛道·赛题三概念验证）。
- 交接前状态：仓库是“可运行 MVP + 合成数据演示”，**没有真正可用的知识库导入/检索闭环，也没有部署到 Nexent**。
- 本轮目标（用户原话：“帮我找到这个项目并且完成需求”）：
  1) 补齐知识库（多格式资料 → 切片 → 证据/图谱 → 检索/诊断）；
  2) 把平台部署起来（Nexent 本机/云端），并把 5 Agent、5 Skill、MCP 服务接入；
  3) 跑通验收（8 条平台对话 + 本机服务级验收）；4) 更新交付文档。

> 补充约束（用户后续明确）：
> - **不向用户索要云端模型 API Key**，模型必须本地方案（最终用 Ollama + Qwen2.5-7B-Instruct Q4_K_M）；
> - 用户已说明：两份交付文档**不要求与代码逐行一致**，但**不能写错/与现状矛盾**。

---

## 2. 总体进度一览

| 阶段 | 内容 | 状态 | 证据位置 |
| --- | --- | --- | --- |
| A 知识库/服务 | 5 格式解析、42 切片、证据 locator、图谱、4 通道检索、诊断、工单、知识变更、覆盖度 | ✅ 完成 | `01_project/maintgraph-ai/`、`03_platform/evidence/local/` |
| B 本机服务级验收 | 8 条验收 + 10 条合成评测 | ✅ 8/8 通过 | `03_platform/evidence/local/acceptance_local.md`、`evaluation/reports/eval_20261208_001243.json` |
| C Nexent 平台部署 | Docker Desktop + WSL2 + Nexent v2.9.1 共 11 容器 | ✅ 完成（本机运行中） | `01_project/.../deploy/nexent/PLATFORM_DEPLOY.md` |
| D 平台资产接入 | 1 个 MCP 服务（10 工具）、5 Skill、5 Agent（已发布） | ✅ 完成 | `03_platform/.platform_state.json`、`.platform_snapshot.json` |
| E 平台内验收 | 8 条对话能走通（8/8 answered），但答案质量未达标 | 🟡 进行中（见 §5 P0） | `03_platform/evidence/platform/`（v3.5 那一轮） |
| F 文档交付 | PLATFORM_DEPLOY/CLOUD_DEMO/INSTALL_PREREQ 已写；两份设计文档尚未对齐更新 | 🟡 部分完成 | `01_project/.../deploy/nexent/*.md`、`04_docs/` |
| G 代码推送 | 本地 7 个 commit 已推送 GitHub + AtomGit | ✅ 完成 | 远程 HEAD=`9dae9b8` |

---

## 3. 已完成工作明细

### 3.1 知识库与知识服务（Phase A）

**代码位置**：`knowledge-service/`

- **多格式导入**（`app/parsers/`，全部自研/依赖已装）：
  - PDF：自研解析器（`pdf_parser.py`，约 950 行，支持 xref/stream/ToUnicode CMap/文本对象解析，保留页码/小节 locator）；另配 PDF 生成器（`scripts/pdfgen.py`）用于造演示资料；
  - DOCX：`python-docx`；XLSX：`openpyxl`（保留工作表+行号）；CSV：编码自动识别；PNG：图片元数据/说明文本；
  - 质量门：`needs_review`、扫描件/无文本告警、人工核验接口 `POST /api/v1/assets/{id}/review`。
- **入库结果**（`knowledge-service/scripts/build_kb.py --reset` 可复现）：
  - 6 文档 / 42 切片 / 47 证据 / 29 实体 / 34 关系 / 5 条合成案例；SQLite `data/maintgraph.db`（随包提供）。
  - 合成资料：CK-6150 维护手册 PDF/DOCX、备件目录 XLSX、报警代码表 CSV、主轴温升趋势 PNG。
- **检索**（`app/services/retrieval.py`）：SQLite FTS5(BM25) + 字符 bigram 向量兜底 + 案例通道 + 图谱通道，加权融合（0.40/0.25/0.20/0.15，旧资料 −0.10）+ 50 条重排，每条命中带 `locator`（页/小节/表行）。
- **诊断**（`app/services/diagnosis.py`）：Top-3 候选原因 + 评分明细 + 反证/缺失信息 + 安全前置 + 域外问题拒答；`run_diagnosis` 落库 `diagnosis_run` 供工单引用。
- **工单与知识治理**（`app/services/workorders.py`）：
  - 工单：诊断 → `draft` → 人工 `approve` → `in_progress/closed`；草稿不允许自称“已批准”。
  - 维修反馈 → `KC-xxxx` 待审知识变更（`pending`）→ 人工审核发布（版本+1，旧版本 `SUPERSEDES`）；Agent 只能产生 pending。
- **覆盖度审计**（新加，`app/services/coverage.py`）：统计 documents/chunks/entities/relations/cases/knowledge_changes + 缺口清单（P0：合成案例、无点检/保养计划、无验收标准；P1：图片无 OCR 文本、缺页/行 locator、同名文档重复；P2：孤立实体、无知识变更、无评测记录）。
- **API**：FastAPI `:8000`（`/api/v1/*`，Swagger `/docs`），前端 Vue3 `:5173`（dev） / 打包产物，9 个页面（工作台/知识资产/资产详情/知识图谱/故障诊断/诊断报告/工单/知识治理/评测）。
- **导出**：`exports/knowledge_base.jsonl`（42 行）+ manifest（kv-0.1.0）。

### 3.2 MCP 服务（10 个工具）

`mcp-server/server.py`，SSE `:8765/sse`（stdio 也支持），通过 `MAINTGRAPH_API=http://127.0.0.1:8000` 访问知识服务。

| 类型 | 工具 |
| --- | --- |
| 只读 | `get_equipment_profile`、`search_manual_evidence`、`search_repair_cases`、`query_equipment_graph` |
| 受控写 | `create_work_order_draft`、`submit_repair_feedback`、`propose_knowledge_update` |
| 本轮新增 | `run_diagnosis`、`list_work_orders`、`audit_knowledge_coverage`（为“开单/反馈/知识审计”三个验收场景补齐闭环） |

> 平台已扫描入库：`ag_tool_info_t` 中 `source=mcp`，`usage=maintgraph-ai`，平台工具 ID **69–79**（含旧 69–75 + 新增 77/78/79；76 是 `outer-apis` 自带测试工具，与项目无关）。

### 3.3 本机验收与评测（已完成、可复跑）

- **本机服务级 8 条验收**（`scripts/acceptance_local.py`）：**8/8 通过**
  - 诊断（3 候选、Top1=润滑脂不足 0.575、安全前置）、报警 ALM-21 引用报警表行、润滑脂 LG-2/2000h 有出处、备件 6206-2RS+上次更换件（7014C/LG-2，synthetic 标注）、工单 `WO-…` draft→人工审批、反馈 `KC-…` pending 且 evidence 来自检索、覆盖度 P0-P2、域外“淬火”拒答。
  - 证据：`03_platform/evidence/local/`（含逐条原始报文）。
- **10 条合成评测集**：Recall@5=0.9、Top-1=0.5、Top-3=0.9、证据支持=1.0、拒答=1.0、P50=179ms、P95=313ms（`evaluation/reports/eval_20261208_001243.json`，仅合成集，不代表真实设备准确率）。

### 3.4 Nexent 平台本机部署（Phase B）

- 系统：Windows 11 家庭版（10.0.26300）+ WSL2 3.0.5 + Docker Desktop 29.10.1（WSL2 后端）。
- 版本：Nexent **v2.9.1**，mainland 镜像源（`ccr.ccs.tencentyun.com/nexent-hub/*`），共 **11 个容器**（web/gateway/config/runtime/ops/mcp/data-process/ES/PG/Redis/MinIO），`restart=always`。
- 关键动作与坑（详见 `01_project/maintgraph-ai/deploy/nexent/PLATFORM_DEPLOY.md`）：
  - `nexent-data-process:v2.9.1` 在 mainland 源不存在 → 拉 `v2.9.0` 后 `docker tag` 成 v2.9.1；
  - Git-Bash/MSYS 会把 `--workdir /opt/backend` 重写成 `<winuxcmd>/opt/...` → `deploy.sh` 改 3 处 `=` 形式（备份 `deploy.sh.bak_msys`）；
  - 登录：Web `http://localhost:3000`，默认超管 `suadmin@nexent.com / Nexent@123`；网关 `http://127.0.0.1:5013`（`POST /api/user/signin` 拿 JWT）。
- 端口映射：web 3000 / gateway 5013 / config 5010 / runtime 5014 / ops 5016 / mcp 5011+5015 / data-process 5012+5555 / ES 9210+9310 / PG 5434 / Redis 6379 / MinIO 9010+9011。

### 3.5 平台资产接入（Phase C）

- **本地大模型**：Ollama v0.40.13，`qwen2.5:7b-instruct`（Qwen2.5-7B-Instruct-Q4_K_M，4.36GB，CUDA 全量 GPU）。平台模型记录 `model_id=1`：`model_factory=OpenAI-API-Compatible`，`base_url=http://host.docker.internal:11434/v1`，`api_key=ollama`，`context_window=32768 / max_input=24576 / max_output=4096 / reserve=1024`（**注意：这是会话结束时刚改的 32k 值；Ollama Modelfile 也已同步 num_ctx=32768**，历史文档里写 8192 是旧值）。
- **MCP**：`mcp_id=1`，name `maintgraph-ai`，SSE `http://host.docker.internal:8765/sse`，`status=true/enabled=true`，平台扫描到 10 个工具（69–79）。
- **Skill（5 个，本地技能）**：`skill_id` 7–11：`asset-ingestion`、`equipment-fault-triage`、`knowledge-quality-audit`、`maintenance-plan-draft`、`repair-feedback-curation`。
- **Agent（5 个，均已 publish）**：`agent_id` 4–8：
  - 4 `knowledge_agent`（知识检索）v14
  - 5 `diagnosis_agent`（故障诊断）v13
  - 6 `maintenance_planner`（维修计划）v13
  - 7 `knowledge_curator`（知识治理）v13
  - 8 `maintgraph_orchestrator`（总控，主 Agent，related_agents 4–7 pin 版本）v13
  - 定义源文件：`deploy/nexent/agents/*.md`；“系统提示词”段可整段粘贴到平台。
- **平台状态文件**：`03_platform/.platform_state.json`（skills/agents/tool_map/版本）、`.platform_snapshot.json`（API 实测快照）、`.tool_ids.json`。

### 3.6 平台联调修复记录（重要经验，接手人必读）

1. **平台租户占位数据问题（会导致 `/api/agent/run` 500 / PermissionError）**：
   - 现象：非 debug 运行 2~3 秒即 `Database operation failed (PermissionError)` + `trajectory.prior_turn_unavailable`；
   - 根因：平台初始化时写入了“占位租户”（`user_tenant_t.tenant_id=''`、artifact 行 `tenant_id='tenant_id'`），而配置在空租户时 fallback 到真实租户 `e1ab5b7d-961a-4c2e-af52-da1fbd45feeb`；运行时的 `ExecutionRepository._owner` 要求 `user_tenant` 行与真实租户一致，否则 `Trajectory owner is no longer authorized`。
   - 处置（已做，数据已修）：把 `suadmin` 的 user_tenant 行指向真实租户、把 `ag_*`/`skill*/mcp/model*`/会话投影等表从占位租户迁到真实租户、artifact 行标 `delete_flag='Y'`、`ag_tool_info_t.author` 批量改租户、skills 目录从 `nexent-data/skills/tenant_id` 移到 `<真实租户>/`。**修复后的平台 PG 数据已 dump 到 `03_platform/nexent_pg_dump.sql`（5MB），可直接恢复。**
2. **模型记录 `PROFILE_STORAGE_INVALID`（改 DB 参数导致 500）**：`model_record_t` 是“profile 编码行”，直接 UPDATE 上下文/温度列会破坏 `resolved_profile(/_REMAINDER)` 与 `extra_params` 校验。正确方式：通过 `POST /api/model/update?display_name=...`（`ModelRequest` **确实支持** `context_window_tokens/max_input_tokens/max_output_tokens/default_output_reserve_tokens/tokenizer_family/capacity_source/temperature/top_p` 等字段），或容器内用 `encode_resolved_model_profile()` 重编码。
3. **进程托管**：ops_bash 启动的后台进程会随 job 生命周期被杀；**必须**用 WMI detached（`Invoke-CimMethod Win32_Process Create` + `.cmd` 包装器）启动常驻服务：
   - 本地栈：`scripts/launch_daemons.py`（或 WMI 方式各启一个 .cmd）；
   - MCP：`scripts/mcp_serve.cmd`（`MCP_TRANSPORT=sse`、`MCP_DISABLE_DNS_REBINDING=1`、`MAINTGRAPH_API=http://127.0.0.1:8000`）。
4. **Skill 目录加载**：平台从容器内 `CONTAINER_SKILLS_PATH/<tenant_id>/<skill_name>/SKILL.md` 读技能正文；目录/租户不匹配会报 “Skill directory is unavailable”，需要把技能目录放到真实租户目录下并重启 config/run。
5. **MCP 工具白名单**：Agent 只能调用自己 enabled 的工具 id；新增 MCP 工具后必须 `GET /api/tool/scan_tool` 入库，再更新 Agent 白名单并 republish，否则模型会 `NameError` 循环。
6. **上下文窗口**：Nexent code-agent 的 tool 输出/历史较长，`num_ctx` 太小会触发 history_summary 压缩，小模型容易被“续写模式”带偏（输出英文续写/代码模板）。建议 `num_ctx ≥ 16k`（本机 32k 可行，8GB 显存下 7B Q4 约 6.6GB）。

### 3.7 文档与交付物（本轮新增/更新）

- `deploy/nexent/PLATFORM_DEPLOY.md` —— 本机 Nexent 部署实录（拓扑/端口/镜像坑/deploy.sh 补丁/Ollama/资产注册/重启运维/FAQ，227 行，**接手首读**）
- `deploy/nexent/README.md` —— 手工注册步骤（控制台操作版）
- `deploy/nexent/INSTALL_PREREQ.md` —— 管理员安装 WSL2+Docker 一页纸
- `deploy/nexent/CLOUD_DEMO.md` —— 公网隧道/云访问说明（Nexent 官方 SaaS 已不存在，只能私有部署，此文档仅供“远程访问本机平台”参考）
- `deploy/nexent/POST_REBOOT.md` —— 重启后恢复步骤
- `deploy/nexent/acceptance.md` —— 8 条平台验收用例与判据
- `docs/DELIVERY_CHECKLIST.md`、`docs/API.md`、`docs/DEMO.md`、`README.md` —— 需求↔实现↔证据对照
- 证据：`deploy/nexent/evidence/local/`（本机 8/8）、`deploy/nexent/evidence/platform/`（平台跑测帧/答案）

---

## 4. 当前运行状态（本机，交接时仍在运行）

### 4.1 服务与端口

| 服务 | 地址 | 状态 |
| --- | --- | --- |
| Nexent Web | http://localhost:3000 | 307（登录页） |
| Nexent 网关 API | http://127.0.0.1:5013 | 正常 |
| Nexent 容器 | 11 个 `nexent-*` | 全部 Up（ES 显示 unhealthy 但可用） |
| 知识服务 API | http://127.0.0.1:8000 | 200（`/api/v1/meta`: docs=6 chunks=42） |
| MCP SSE | http://127.0.0.1:8765/sse | 200 |
| Ollama | 0.0.0.0:11434 | `qwen2.5:7b-instruct` 可用 |
| 前端 dev | http://127.0.0.1:5173 | 未启动（需要时 `start.bat` 或 `dev_servers.py start`） |

### 4.2 数据现状（`data/maintgraph.db`）

`equipment 1 / asset_document 6 / document_chunk 42 / evidence 47 / repair_case 5 / entity 29 / relation 34 / diagnosis_run 9 / work_order 2 / repair_feedback 3 / knowledge_change 3 / audit_log 23`。

### 4.3 账号

- Nexent：`suadmin@nexent.com` / `Nexent@123`（默认，**生产必改**；本机私有部署，交接包内不要外传）
- 平台 API：JWT（`POST /api/user/signin` → `data.session.access_token`）
- Ollama：无鉴权，`api_key` 任意（平台里填 `ollama`）
- 本机 Windows 账户 `mingr` 属管理员组但受 UAC 过滤；装 Docker/WSL 等需管理员授权（当时由用户输入管理员密码完成，密码不在交接包内）。

---

## 5. 未完成事项（按优先级）

### P0（必须做，否则平台验收不算过）

1. **平台内 8 条问答的质量调优**（当前 v3.5 那轮“8/8 answered”只是“有回答”，其中 q1/q2/q5/q6/q8 的 final_answer 是 `<code>` 模板/重复调用工具的残留；q7 缺统计与 P0/P1/P2 标签）。
   - 已完成铺垫：orchestrator 提示词已重写到 v3.7（`deploy/nexent/agents/orchestrator.md`，精简到约 2k 字符，强制 `<code>` 调用格式、同工具同参只调一次、拿到结果立即 final_answer、四段格式、locator、synthetic 标注、WO draft/KC pending/覆盖度 P0-P2 必备）；orchestrator 已补全 10 工具白名单；模型上下文已从 16k 提升到 32k。
   - **建议第一步**：把 `qwen3:8b` 也建好（GGUF 已下载：`C:\Users\mingr\.ollama\gguf2\qwen3\Qwen3-8B-Q4_K_M.gguf`，4.68GB；`Modelfile` 与 `scripts/qwen3_create.cmd` 已备好，只需执行 `ollama create qwen3:8b -f Modelfile`），在平台 `POST /api/model/create` 新建模型记录（`base_url=http://host.docker.internal:11434/v1`、`context_window_tokens=16384/32768` 按显存取舍），把 5 个 Agent 的 `model_ids` 指向新模型并 republish，然后重跑 `scripts/nexent_acceptance.py` 对比。
   - 若 Qwen3-8B 仍不稳：优先**简化编排**（orchestrator 只路由、不直接调诊断/写工具；或把 q5/q6 场景改成“子 Agent 直接办完”），而不是继续堆提示词。
2. **重跑平台 8 条验收并留存证据**：`python scripts/nexent_acceptance.py` → `deploy/nexent/evidence/platform/`；再用浏览器（3000 登录）截图 8 条对话 + 工具轨迹（`01-triage.png` … `08-refusal.png`，见 `acceptance.md` 第 4 列）。
3. **两份设计文档对齐更新**（`04_docs/`；用户已同意“不要求与代码逐行一致”，但别写错）：
   - MCP 工具 7 → **10**（新增 run_diagnosis/list_work_orders/audit_knowledge_coverage）；
   - 新增覆盖度审计接口/页面能力；
   - 部署章节改为“本机 Docker + Ollama 本地模型 + Nexent v2.9.1 私有部署”（云 SaaS 已不可用）；
   - 验收/指标与 `acceptance_local.md`、`eval_*.json` 对齐；补“合成数据”诚实声明。

### P1（收尾/交付质量）

4. **更新仓库内文档与新事实对齐**：`deploy/nexent/README.md`（现在写 7 工具/无 Docker，已过时）、`README.md` §7/§8、`docs/DELIVERY_CHECKLIST.md` 第 10 项（Nexent 接入由 🟡 更新为“已部署+证据”）、`PLATFORM_DEPLOY.md` 里 `num_ctx=8192`→实际 32768、`max_input` 值等。
5. **清理临时/调试文件**：`scripts/_get_models.py`、`_print_snap.py`、`_probe_*.py`、`_set_ctx.py`、`_snapshot_platform.py` 可保留作运维工具但建议整理进 `scripts/ops/` 并在 README 注明；`deploy/nexent/agents/orchestrator.md.bak_v35` 是备份，确认后删除。
6. **磁盘空间**：C 盘仅剩 **9.5GB**（98% 占用）。`01_project/maintgraph-ai/tools/` 里有 Docker/WSL 安装包 1.3GB（交接包已排除），可清理；Ollama 模型共约 9GB（qwen2.5 + qwen3 gguf）。
7. **ES 健康检查**：`nexent-elasticsearch` 显示 unhealthy（分片分配中），当前不影响使用；如后续检索异常，先看 `docker logs nexent-elasticsearch`。

### P2（可选增强）

8. 平台 UI 截图与演示录屏（交给演示人）。
9. 扫描件 OCR、真实设备资料接入（设计说明书写明为后续阶段）。
10. 一键启动脚本整合（`start.bat` 目前只起前端+本地栈，Nexent 依赖 Docker Desktop 自启 + Ollama 自启，可写一个总控脚本）。

---

## 6. 接手后第一步（Checklist）

```text
□ 1. 验证环境（Windows + Docker Desktop + WSL2 + Ollama）
     docker ps | grep nexent        # 期望 11 个 Up
     curl -m 3 http://127.0.0.1:11434/api/tags
     curl -m 3 http://127.0.0.1:8000/api/v1/healthz
□ 2. 恢复平台数据（若换机器/重建过）：docker exec -i nexent-postgresql psql -U root -d nexent < 03_platform/nexent_pg_dump.sql
□ 3. 起本地栈：cd 01_project/maintgraph-ai && start.bat（或 .venv\Scripts\python.exe -X utf8 deploy\scripts\dev_servers.py start）
□ 4. 复跑本机验收：.venv\Scripts\python.exe -X utf8 scripts\acceptance_local.py   # 期望 8/8
□ 5. 复跑端到端：.venv\Scripts\python.exe -X utf8 scripts\e2e_local.py            # 期望 API 11 项 + MCP 10 工具 PASS
□ 6. 登录平台 http://localhost:3000（suadmin@nexent.com / Nexent@123）确认 5 Agent、5 Skill、MCP 10 工具在位
□ 7. 重跑平台验收：.venv\Scripts\python.exe scripts\nexent_acceptance.py
□ 8. 按 §5 P0 做模型/提示词调优 → 重跑 → 浏览器截图存档
□ 9. 更新文档 → git commit → push（origin / atomgit 两个远端）
```

---

## 7. 常用命令速查

```bash
# 仓库根目录
cd C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai

# 重建知识库（会重置 data/maintgraph.db 与合成资料）
.venv\Scripts\python.exe -X utf8 knowledge-service\scripts\build_kb.py --reset

# 本地栈（API 8000 / MCP 8765）
.venv\Scripts\python.exe -X utf8 deploy\scripts\dev_servers.py start|status|stop
# 或 start.bat / stop.bat

# 本机验收 / 端到端 / 导出
.venv\Scripts\python.exe -X utf8 scripts\acceptance_local.py
.venv\Scripts\python.exe -X utf8 scripts\e2e_local.py
.venv\Scripts\python.exe -X utf8 knowledge-service\scripts\export_kb.py

# 平台服务（脚本，需在平台起来后）
.venv\Scripts\python.exe scripts\nexent_create_agents.py   # 幂等：建模型+技能+Agent（首次）
.venv\Scripts\python.exe scripts\nexent_update_agents.py   # 按 md 更新并 republish 全部 Agent
.venv\Scripts\python.exe scripts\nexent_acceptance.py      # 平台 8 条验收（SSE 帧归档）

# Ollama 模型
"C:\Users\mingr\AppData\Local\Programs\Ollama\ollama.exe" list
curl -s http://127.0.0.1:11434/api/tags
# qwen3:8b 构建（已下载 gguf）：
cmd /c scripts\qwen3_create.cmd

# Nexent 平台重启（容器自启；若需手动拉起）
cd ..\nexent
bash deploy\deploy.sh --defaults docker --version v2.9.1
```

---

## 8. 已知坑与经验沉淀（按踩坑顺序）

| # | 坑 | 结论/做法 |
| --- | --- | --- |
| 1 | `nexent-data-process:v2.9.1` 在 ccr mainland 不存在 | 拉 v2.9.0 后 `docker tag` 成 v2.9.1；其余镜像正常 |
| 2 | MSYS 参数改写 `--workdir /opt/...` | `deploy.sh` 3 处改 `--workdir=/opt/...`；`MSYS_NO_PATHCONV` 无效 |
| 3 | Docker Hub 被墙 / manifest 403 | 用 daocloud 代理 + ccr；`docker.io` 直连不可用 |
| 4 | WSL2 未安装 / Windows 家庭版 | `wsl --install` 需管理员 + 重启；用 `winget install 9P9TQF7MRM4R`（MS Store WSL）可绕开；`VirtualMachinePlatform` 需 DISM 启用 |
| 5 | 非管理员账户装 Docker | `Start-Process -Verb RunAs` 走 UAC；用户不点会报 “operation canceled by user” |
| 6 | 后台进程被 job 生命周期杀掉 | 常驻进程必须 WMI detached + `.cmd` 包装；不要用 ops_bash 长驻 |
| 7 | Ollama 模型下载限速（registry 95% 后 60KB/s） | 改用 ModelScope 单文件 GGUF（`lmstudio-community/Qwen2.5-7B-Instruct-GGUF` 4.36GB，6MB/s）；**split gguf 不能字节拼接**（会 `output_norm.weight not found`） |
| 8 | 8GB 显存 | 7B Q4_K_M 可全量上 GPU；`num_ctx` 32k 时 KV≈1.9GB 总量约 6.6GB，可用；再大 OOM |
| 9 | Nexent 租户占位数据 → 500 PermissionError | 修 PG：user_tenant/ag_* 迁到真实租户、artifact 行删除；dump 已存 |
| 10 | 模型记录 profile 校验 500 | 用 `/api/model/update` 或 `encode_resolved_model_profile()`，勿直接 UPDATE 列 |
| 11 | 技能目录不可用 | `CONTAINER_SKILLS_PATH/<真实租户>/<skill>/SKILL.md`，放错租户报 “Skill directory is unavailable” |
| 12 | Agent 工具白名单漏工具 → NameError 循环 | scan_tool → 更新白名单 → republish；编排器白名单要含全部 10 个 MCP 工具 |
| 13 | 小模型 + 长上下文 → 输出 `<code>` 模板/英文续写 | 提示词强制格式 + 同工具同参只调一次 + 拿结果立即 final_answer；必要时换 Qwen3-8B/32k |
| 14 | Windows 预览/办公文件占用 | 生成 docx 时若 Word 打开会锁文件；用副本 |

---

## 9. 文件地图（交接包内）

```text
handover_20261208/
├─ README_交接总览.md                 ← 本文件（先读）
├─ 机维智链_项目交接报告_20261208.docx ← 本文件的 Word 版
├─ 01_project/maintgraph-ai/          ← 项目快照（含 .git，已排除 .venv/node_modules/tools/logs 大文件）
│   ├─ knowledge-service/             ← FastAPI 知识库/检索/诊断/工单/覆盖度
│   ├─ mcp-server/server.py           ← MCP 10 工具（SSE/stdio）
│   ├─ frontend/                      ← Vue3 前端（源码 + dist）
│   ├─ deploy/nexent/                 ← ★ 平台部署资产 + 7 份部署/验收文档 + 证据
│   ├─ scripts/                       ← 验收/平台注册/运维脚本
│   ├─ data/maintgraph.db             ← 演示知识库（SQLite，已含本轮数据）
│   ├─ exports/                       ← 知识导出 JSONL
│   └─ evaluation/                    ← 评测集与报告
├─ 02_nexent_deploy/deploy/           ← Nexent v2.9.1 部署目录（含已打补丁的 deploy.sh）
├─ 03_platform/
│   ├─ nexent_pg_dump.sql             ← 平台 PostgreSQL 全量 dump（含租户修复、5 Agent、5 Skill、10 工具、model_id=1）
│   ├─ .platform_state.json/.platform_snapshot.json/.tool_ids.json
│   ├─ exports/knowledge_base.jsonl   ← 知识导出
│   └─ evidence/                      ← local(8/8) + platform(8 条跑测) 证据
├─ 04_docs/                           ← 两份设计文档（V1.1 说明书 / V1.0 执行手册）+ V1.0 历史版
└─ 05_environment/                    ← 机器/版本/端口/启动停止说明
```

---

## 10. 风险与限制（必须向评审/用户如实说明）

1. **全部数据为合成/演示数据**（文件名、案例 ID 带 SYN），指标只在合成集上测量，不代表真实设备准确率；系统不控制设备、不替代规程。
2. 本机为 **8GB 显存消费级显卡**，只能跑 7B/8B 4bit；平台内问答质量受此限制，换更大模型（云端或 24GB+ 显卡）会明显改善。
3. Nexent 官方**已无公有 SaaS**（`nexent.ai` 已跳转到其他站点），本项目采用**本机私有部署**；交接机需要 Docker Desktop + WSL2。
4. 平台默认账号 `Nexent@123` 仅限本机演示；对外演示前必须改密/换账号。
5. C 盘空间仅剩 ~9.5GB，重建平台镜像/再下模型前先清理。
6. 交接包不包含：Docker 镜像（约 20GB，需重新 pull）、Ollama 模型 blob（约 9GB，可用 gguf 重建）、`.venv`/`node_modules`（可重装）。

---

## 11. 参考文档（按阅读顺序）

1. `01_project/maintgraph-ai/deploy/nexent/PLATFORM_DEPLOY.md`（平台部署实录，必读）
2. `01_project/maintgraph-ai/README.md`（本地一键启动/演示流程）
3. `01_project/maintgraph-ai/docs/DELIVERY_CHECKLIST.md`（需求↔实现↔证据对照）
4. `01_project/maintgraph-ai/docs/API.md`（API 一览）
5. `03_platform/evidence/local/acceptance_local.md`（本机 8/8 证据）
6. `03_platform/evidence/platform/acceptance_platform.md`（平台 8 条最近一轮结果，注意质量未达标）
7. `04_docs/机维智链_项目研发设计说明书_V1.1.docx`、`机维智链_内部执行手册_V1.0.docx`（需求源）
8. `05_environment/ENVIRONMENT.md`（环境与启动停止）
