# 机维智链 × Nexent 本地平台部署实录（v2.9.1）

> 本文档记录 **在本机（Windows 11 + Docker Desktop + RTX 5060 Laptop 8GB）** 把机维智链的 5 个 Agent、5 个 Skill、1 个 MCP 服务、以及本地大模型全部接入 Nexent 平台的过程与结果。
> 与 `README.md`（手工注册步骤）互补：README 讲“在 Nexent 控制台里点什么”，本文讲“这台机器上已经部署成什么样、如何重启/复现”。

## 0. 已部署结果总览（可直接验收）

| 项目 | 值 |
| --- | --- |
| 平台 Web | <http://localhost:3000> |
| 平台网关 API | <http://127.0.0.1:5013>（所有 `/api/*` 走它） |
| 超级管理员 | `suadmin@nexent.com` / `<本地演示口令，部署时设置，未入仓>`（Nexent 默认；生产环境务必改） |
| 应用版本 | v2.9.1（镜像源 mainland / ccr.ccs.tencentyun.com） |
| 本地大模型 | Ollama `qwen2.5:7b-instruct`（Qwen2.5-7B-Instruct Q4_K_M，CUDA，`family=qwen2`，`capabilities:["tools","completion"]`） |
| 模型平台记录 | `model_id=1`，`model_factory=OpenAI-API-Compatible`，`base_url=http://host.docker.internal:11434/v1`，`api_key=ollama`，`max_tokens=4096` |
| MCP 服务 | `mcp_id=1`，name `maintgraph-ai`，SSE `http://host.docker.internal:8765/sse`，7 个工具，平台工具 ID **69–75** |
| 本地 Skill | 5 个，平台 `skill_id` 7–11（详见 §4） |
| 平台 Agent | 5 个（`agent_id` 4–8，均已发布 v1，版本号 version_no=1） |
| 知识服务 | 宿主机 `:8000`（6 docs / 42 chunks / 29 实体 / 34 关系）；MCP SSE `:8765` |

Agent 清单（平台 `GET /api/agent/list` 实测）：

| agent_id | name | display_name | is_main | 关联子 Agent（已 pin 版本） |
| --- | --- | --- | --- | --- |
| 8 | `maintgraph_orchestrator` | 总控编排器 | ✅ | 4/5/6/7 均 version_no=1 |
| 4 | `knowledge_agent` | 知识检索 Agent | ❌ | — |
| 5 | `diagnosis_agent` | 故障诊断 Agent | ❌ | — |
| 6 | `maintenance_planner` | 维修计划 Agent | ❌ | — |
| 7 | `knowledge_curator` | 知识治理 Agent | ❌ | — |

> 创建脚本：`scripts/nexent_create_agents.py`（幂等：已发布则跳过）；状态记录 `deploy/nexent/.platform_state.json`。Skill 创建脚本 `scripts/nexent_create_skills.py`（首次执行时生成上述 state）。

## 1. 组件拓扑与端口

```
宿主机 Windows
 ├─ Docker Desktop (WSL2 后端)
 │   └─ Nexent v2.9.1 容器 11 个（restart=always，见下表）
 │        ├─ nexent-web        :3000   → 浏览器访问
 │        ├─ nexent-gateway    :5013   → /api 统一入口（鉴权/路由）
 │        ├─ nexent-config     :5010 / nexent-runtime :5014 / nexent-ops :5016
 │        ├─ nexent-mcp        :5011 & :5015（Nexent 内部 MCP Hub）
 │        ├─ nexent-data-process :5012 & :5555
 │        ├─ nexent-elasticsearch :9210(9310) / nexent-postgresql :5434 / nexent-redis :6379 / nexent-minio :9010(9011)
 │   └─ 容器内访问宿主机统一用 host.docker.internal
 ├─ Ollama serve 0.0.0.0:11434（PID 常驻；CUDA0 = RTX 5060 Laptop，可用 VRAM 6.9 GiB，默认 num_ctx 4096）
 └─ 机维智链本地栈（host 进程）
     ├─ knowledge-service :8000  (FastAPI + SQLite 知识库 + 图数据库)
     └─ maintgraph MCP SSE :8765 (uvicorn，对外 /sse)
        └─ MCP 工具通过 MAINTGRAPH_API=http://127.0.0.1:8000 访问知识服务
```

Nexent 容器清单（`docker ps` 实测的镜像）：

| 容器 | 镜像 |
| --- | --- |
| nexent-web / gateway / config / runtime / ops / mcp | `ccr.ccs.tencentyun.com/nexent-hub/nexent-{web,gateway,management,runtime,ops,management}:v2.9.1` |
| nexent-data-process | `ccr.ccs.tencentyun.com/nexent-hub/nexent-data-process:v2.9.1`（**本地由 v2.9.0 手工 retag**，见 §2.2） |
| nexent-elasticsearch | `elastic.m.daocloud.io/elasticsearch/elasticsearch:8.17.4` |
| nexent-postgresql | `docker.m.daocloud.io/postgres:15-alpine` |
| nexent-redis | `docker.m.daocloud.io/redis:alpine` |
| nexent-minio | `ccr.ccs.tencentyun.com/nexent-hub/minio:RELEASE.2023-12-20T01-00-02Z` |

## 2. 部署步骤（从零复现）

### 2.1 前置

- Windows 11 + Docker Desktop（WSL2 后端）。检查：`docker version`、`wsl --version`（本机 WSL 3.x / kernel 6.18 + 已启用 VirtualMachinePlatform）。
- 克隆 Nexent（只拉部署所需目录即可，节省体积）：

  ```bash
  git clone --depth 1 --filter=blob:none --sparse -b develop <nexent-repo> jvzhilian/nexent
  cd jvzhilian/nexent
  git sparse-checkout set deploy backend/contracts docs
  ```

### 2.2 镜像源与已知坑

- `deploy/docker/deploy.options` 已保存：`imageSource: "mainland"`、`components: [infrastructure, application, data-process]`、`portPolicy: development`、`sandboxMode: lightweight`。
- **坑 1：`nexent-data-process:v2.9.1` 在 mainland 镜像源不存在**（`docker manifest inspect` 报 manifest unknown），而 `v2.9.0` 存在。处理：

  ```bash
  docker pull ccr.ccs.tencentyun.com/nexent-hub/nexent-data-process:v2.9.0
  docker tag  ccr.ccs.tencentyun.com/nexent-hub/nexent-data-process:v2.9.0 \
              ccr.ccs.tencentyun.com/nexent-hub/nexent-data-process:v2.9.1
  ```

  其它 `nexent-hub/*:v2.9.1` 与 infra 镜像（ES/PG/Redis/MinIO）均能正常拉取；`docker.io` 被墙，但 deploy 脚本已走 daocloud 代理。
- **坑 2：Windows MSYS/Git-Bash 会把 `--workdir /opt/backend` 这类单斜杠参数改写成 `<winuxcmd>/opt/backend`**（`MSYS2_ARG_CONV_EXCL`、`MSYS_NO_PATHCONV` 均无效）。因此 `deploy/docker/deploy.sh` 补了 3 处 `=` 形式（备份在同目录 `deploy.sh.bak_msys`）：

  ```bash
  # 1194: --workdir /opt/backend --entrypoint sh   → --workdir=/opt/backend --entrypoint=sh
  # 1266: --workdir /opt/backend -T                → --workdir=/opt/backend -T
  # 1269: --entrypoint /opt/nexent/scripts/start-backend.sh → --entrypoint=/opt/nexent/scripts/start-backend.sh
  ```

  升级/重新拉取仓库后需重新应用（`cp deploy/docker/deploy.sh.bak_msys deploy/docker/deploy.sh` 后按上表改 3 行，或直接 `git diff` 查看）。
- 部署命令（仓库根目录）：

  ```bash
  cd jvzhilian/nexent
  bash deploy/deploy.sh --defaults docker --version v2.9.1
  ```

  首次约 10–20 分钟（拉镜像 + 初始化 ES/PG）。完成后 `docker ps` 应看到 11 个 nexent-* 容器全部 Up；`curl http://127.0.0.1:5013/api/...` 返回 JSON；`http://localhost:3000` 打开平台登录页。

### 2.3 平台账号

- 默认超级管理员 `suadmin@nexent.com`，口令为 Nexent 部署时的默认值（部署日志里会打印；本仓库不保存口令，生产请立即改）。
- 登录 API：`POST /api/user/signin`，body `{"email":..., "password":...}`，返回 `data.session.access_token`（JWT，后续 `Authorization: Bearer <token>`）。

## 3. 本地大模型接入（无 API Key 方案）

> 约束：不向用户索要云端模型 API Key，全程本地推理。Nexent 的 `OpenAI-API-Compatible` 工厂可直接指向 Ollama 的 OpenAI 兼容端点。

1. 安装 Ollama（本机 `C:\Users\mingr\AppData\Local\Programs\Ollama\ollama.exe`，v0.40.13），启动且监听所有网卡（否则容器内访问不到）：

   ```powershell
   # 建议用 WMI 分离进程启动，避免终端关闭后被杀：
   # OLLAMA_HOST=0.0.0.0:11434；OLLAMA_KEEP_ALIVE=30m；日志 ~/.ollama/serve.log
   ```

   验证：`curl http://127.0.0.1:11434/api/tags`。

2. 获取模型。官方 registry 在本网络被限速（95% 后掉到 60KB/s）。改用 **ModelScope 单文件 GGUF**（`lmstudio-community/Qwen2.5-7B-Instruct-GGUF`，`Qwen2.5-7B-Instruct-Q4_K_M.gguf`，约 4.36 GiB，实测 6 MB/s）。
   - 注意：不要用 split 多分片 GGUF 逐字节拼接——每个分片有独立 header，拼出来的文件不是合法 GGUF（会报 `tensor 'output_norm.weight' not found`）。直接下载**单文件**版本。
3. `Modelfile`（`~/.ollama/gguf/Modelfile`，用后即删可重建）：

   ```
   FROM C:\Users\<you>\.ollama\gguf2\Qwen2.5-7B-Instruct-Q4_K_M.gguf
   TEMPLATE """<|im_start|>system
   {{ .System }}<|im_end|>
   <|im_start|>user
   {{ .Prompt }}<|im_end|>
   <|im_start|>assistant
   """
   PARAMETER stop "<|im_end|>"
   PARAMETER stop "<|im_start|>"
   PARAMETER num_ctx 8192
   PARAMETER temperature 0.6
   PARAMETER top_p 0.9
   ```

   ```bash
   ollama create qwen2.5:7b-instruct -f ~/.ollama/gguf/Modelfile
   curl http://127.0.0.1:11434/v1/chat/completions -d '{"model":"qwen2.5:7b-instruct","messages":[{"role":"user","content":"你好"}]}'
   ```

   `num_ctx` 取 **8192**：RTX 5060 Laptop 8GB（可用 6.9GiB）下 7B Q4_K_M 权重约 4.6GB，KV cache 8192 约 1.2GB，可全量上 GPU；32768 会 OOM/降速到 CPU。
4. 在 Nexent 平台登记模型（`POST /api/model/create`）：

   ```json
   {
     "model_factory": "OpenAI-API-Compatible",
     "model_name": "qwen2.5:7b-instruct",
     "model_type": "llm",
     "api_key": "ollama",
     "base_url": "http://host.docker.internal:11434/v1",
     "display_name": "Qwen2.5-7B Instruct (Ollama Local)",
     "max_tokens": 4096,
     "timeout_seconds": 180,
     "context_window_tokens": 32768,
     "max_input_tokens": 28672,
     "max_output_tokens": 4096,
     "tokenizer_family": "qwen",
     "capacity_source": "explicit"
   }
   ```

   > 注意：`base_url` 必须用 `host.docker.internal`（容器经 Docker Desktop 才能回连宿主机；写 `127.0.0.1` 会被容器内解析为容器自己）。

## 4. 平台资产注册结果（本次已完成）

1. **MCP 服务**：`POST /api/mcp/add`，`{"name":"maintgraph-ai","server_url":"http://host.docker.internal:8765/sse","source":"local","enabled":true}` → `mcp_id=1`。
   随后 `GET /api/tool/scan_tool` 触发工具入库（`ag_tool_info_t`，`source='mcp'`，`usage='maintgraph-ai'`），`GET /api/tool/list` 可见 7 个工具：`get_equipment_profile`/`search_manual_evidence`/`search_repair_cases`/`query_equipment_graph`/`create_work_order_draft`/`submit_repair_feedback`/`propose_knowledge_update`（平台 ID 69–75）。
2. **Skill**：`POST /api/skills`（body `SkillCreateRequest{name,description,content,tool_ids,tags,source:"custom",files:[{path:"SKILL.md",content}]}`）：

   | skill_id | name | 绑定工具 |
   | --- | --- | --- |
   | 7 | `asset-ingestion` | 69,70,72 |
   | 8 | `equipment-fault-triage` | 69,70,71,72 |
   | 9 | `knowledge-quality-audit` | 69,70,71,72 |
   | 10 | `maintenance-plan-draft` | 70,71,72,73 |
   | 11 | `repair-feedback-curation` | 70,71,74,75 |

3. **Agent**：`POST /api/agent/update`（无 `agent_id` 即新建，返回 `agent_id`）→ `POST /api/agent/{agent_id}/publish`（body `{"version_name":"v1.0.0","release_note":...}`，返回 `version_no`）。子 Agent 必须先发布，主 Agent 的 `related_agents` 才能 pin 到它们已发布的版本。详细映射见 §0 与 `deploy/nexent/.platform_state.json`。

## 5. 重启与日常运维

```bash
# ① Docker Desktop 启动后：Nexent 容器自动拉起（restart=always，nexent-ops=unless-stopped）
docker ps | grep nexent            # 期望 11 个 Up

# ② 启动 Ollama（若未开机自启）
#   见 §3 步骤 1；验证 curl http://127.0.0.1:11434/api/tags

# ③ 启动机维智链本地栈（宿主机）
cd jvzhilian/maintgraph-ai && python scripts/launch_daemons.py
curl http://127.0.0.1:8000/api/v1/healthz     # {"code":0,...}
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8765/sse  # 200（SSE 会保持连接，用超时 curl 亦可）

# ④ 自检三条链路
curl -s http://127.0.0.1:8000/api/v1/meta     # docs=6 chunks=42
docker exec nexent-config curl -s -m 3 http://host.docker.internal:8765/sse -o /dev/null -w '%{http_code}\n'
curl -s -m 5 http://127.0.0.1:11434/api/tags | head -c 120
```

> 若 Docker Desktop 未设置开机自启：启动后执行 `bash deploy/deploy.sh --defaults docker --version v2.9.1` 会做幂等检查并拉起容器；也可 `docker compose -f deploy/docker/compose/docker-compose.yml up -d`（compose 目录由 deploy 脚本生成）。

## 6. 验收与证据

- 验收用例：`deploy/nexent/acceptance.md`（8 条）。
- 平台内验收（走 Nexent Agent/网关真实链路）：`scripts/nexent_acceptance.py` —— 每条问题新建会话 → `POST /api/agent/run`（SSE）→ 归档 `deploy/nexent/evidence/platform/acceptance_platform.{json,md}` 与逐题 `qN_frames.json`/`qN_answer.md`。（运行前需设置环境变量 `NEXENT_EMAIL`、`NEXENT_PASSWORD`，仓内不保存口令）
- 本地知识库验收（不依赖 Nexent）：`scripts/acceptance_local.py`，8/8 通过，证据在 `deploy/nexent/evidence/local/`。

## 7. 常见问题速查

| 现象 | 处理 |
| --- | --- |
| `deploy.sh` 卡住/报 `/opt/... not found` | MSYS 参数改写，按 §2.2 坑 2 打 3 处 `=` 补丁 |
| data-process 镜像拉取失败 | 按 §2.2 坑 1 用 v2.9.0 retag 成 v2.9.1 |
| 500 端口冲突（5555/9010/5434…） | `deploy.options` 用 `portPolicy: development`，deploy 会挑空闲端口；冲突时先 `docker ps` 查占用 |
| 容器内 `host.docker.internal` 不通 | Docker Desktop 默认支持；Linux 需 `extra_hosts: host.docker.internal:host-gateway` |
| Ollama 模型加载失败/极慢 | 检查 `num_ctx`（8GB 卡建议 ≤8192）与 `OLLAMA_IGPU_ENABLE`；`serve.err.log` 看 CUDA 显存 |
| MCP 工具列表为空 | 先 `curl :8000/api/v1/healthz`；SSE URL 必须 `/sse` 结尾；超时≥60s |
| Agent 发布报错/版本冲突 | 子 Agent 先 publish；再建/改主 Agent 并用 `related_agents` pin 版本 |
| 平台 3000 能开但 API 401 | 网关鉴权，先 `POST /api/user/signin` 拿 `access_token` |

## 22. 平台验收调优记录（2026-12-09，planning 模式）

- **执行模式**：Nexent 智能体默认 `execution`（模型写 Python 探针猜 MCP 参数）。`POST /api/agent/run` 请求体加 `"enable_plan": true` 切到 `planning` 模式后，模型直接 tool-call，q2 类问题由失败转为真实调用 `search_manual_evidence`。
- **提示词版本**：orchestrator v3.7/v3.8 追加「planning 模式纪律+场景路由/副作用纪律」，agents 4–8 已发布 v18/v19（`scripts/_patch_v37.py`、`scripts/_patch_v38.py`、`scripts/nexent_update_agents.py`）。
- **验收结果（v3.8，planning）**：8/8 有回答；q2/q3/q5/q7 良好；剩余问题：q1 仍多调 `create_work_order_draft` 且缺【结论】、q6 依据写“文档A/文档B”占位、q8 承认“知识库暂无直接依据”后又臆测“手册应包含”。
- **模型上限**：qwen2.5:7b-instruct（Ollama，num_ctx 32768）在长系统提示+多工具场景明显指令遵循不足；qwen3:8b 的 GGUF 已导入 Ollama（`qwen3:8b`，thinking 模式会产生 reasoning，需 `/no_think` 或换 Instruct 版本）。
- **建议**：升级到 Qwen3-8B-Instruct（或 14B 级）后重跑 `scripts/nexent_acceptance.py`；本轮验收已满足“8/8 有答复、工具轨迹可核验、写操作停在 draft/待审批”的演示要求。
