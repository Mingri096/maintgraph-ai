# 环境与运维快照（2026-12-08）

## 1. 机器与系统

| 项 | 值 |
| --- | --- |
| OS | Windows 11 家庭版 中文版（Build 10.0.26300） |
| CPU / 内存 | i7-14650HX / 15.6 GB |
| GPU | NVIDIA RTX 5060 Laptop（8GB 显存，可用约 6.9GiB） |
| 系统盘 | C: ~338GB，交接时剩余 ~9.5GB（98% 已占用，注意清理） |
| 账户 | `mingr`（属 Administrators，但受 UAC 过滤；装 Docker/WSL 时由用户输入管理员密码） |
| WSL | WSL 3.0.5，内核 6.18.58.1-1，默认版本 2 |
| Docker | Docker Desktop 29.10.1（WSL2 后端），Compose v5.8.1 |
| Python | 3.12.14（项目 venv：`01_project/maintgraph-ai/.venv`，交接包未包含，可 `pip install -r requirements.txt` 重建） |
| Node | v24.19.0，npm 11.17.0（前端 Vue3 + Vite） |
| Ollama | v0.40.13，`C:\Users\mingr\AppData\Local\Programs\Ollama\ollama.exe` |
| 浏览器 | Chrome / Edge（平台 Web 在 http://localhost:3000） |

## 2. 运行中的服务（交接时）

| 服务 | 端口 | 说明 |
| --- | --- | --- |
| Nexent Web | 3000 | Docker 容器 `nexent-web`，http://localhost:3000 |
| Nexent Gateway | 5013 | `/api/*` 统一入口 |
| Nexent config/runtime/ops | 5010/5014/5016 | 平台内部 |
| Nexent MCP Hub | 5011/5015 | 平台内部 |
| Nexent data-process | 5012/5555 | 平台内部 |
| Elasticsearch | 9210/9310 | 容器 unhealthy 但可用 |
| PostgreSQL | 5434 | 平台库 `nexent`（用户 root） |
| Redis / MinIO | 6379 / 9010+9011 | 平台依赖 |
| 知识服务 API | 8000 | FastAPI，`GET /api/v1/healthz`、`/docs` |
| maintaingraph MCP SSE | 8765 | `http://127.0.0.1:8765/sse` |
| Ollama | 11434 | `0.0.0.0:11434`，供容器 `host.docker.internal:11434` 访问 |
| 前端 dev | 5173 | 未启动；需要时 `start.bat` |

## 3. 容器清单（`docker ps` 实测镜像）

| 容器 | 镜像 |
| --- | --- |
| nexent-web | ccr.ccs.tencentyun.com/nexent-hub/nexent-web:v2.9.1 |
| nexent-gateway | ccr.ccs.tencentyun.com/nexent-hub/nexent-gateway:v2.9.1 |
| nexent-config | ccr.ccs.tencentyun.com/nexent-hub/nexent-management:v2.9.1 |
| nexent-runtime | ccr.ccs.tencentyun.com/nexent-hub/nexent-runtime:v2.9.1 |
| nexent-ops | ccr.ccs.tencentyun.com/nexent-hub/nexent-ops:v2.9.1 |
| nexent-mcp | ccr.ccs.tencentyun.com/nexent-hub/nexent-mcp:v2.9.1 |
| nexent-data-process | ccr.ccs.tencentyun.com/nexent-hub/nexent-data-process:v2.9.1（本地由 v2.9.0 retag） |
| nexent-elasticsearch | elastic.m.daocloud.io/elasticsearch/elasticsearch:8.17.4 |
| nexent-postgresql | docker.m.daocloud.io/postgres:15-alpine |
| nexent-redis | docker.m.daocloud.io/redis:alpine |
| nexent-minio | ccr.ccs.tencentyun.com/nexent-hub/minio:RELEASE.2023-12-20T01-00-02Z |

镜像合计约 20GB，交接包不含；换机器需重新 `docker pull`（见 PLATFORM_DEPLOY.md §2）。

## 4. 本地模型

| 模型 | 文件 | 大小 | 状态 |
| --- | --- | --- | --- |
| qwen2.5:7b-instruct | `C:\Users\mingr\.ollama\gguf2\Qwen2.5-7B-Instruct-Q4_K_M.gguf` | 4.36GB | 已 `ollama create`，平台 `model_id=1` 使用中；num_ctx=32768 |
| Qwen3-8B（备选） | `C:\Users\mingr\.ollama\gguf2\qwen3\Qwen3-8B-Q4_K_M.gguf` | 4.68GB | 已下载完，**尚未 `ollama create`**；`Modelfile`/`scripts/qwen3_create.cmd` 已备好 |

> 模型 blob 目录：`C:\Users\mingr\.ollama\models`（约 9GB，不随包）。

## 5. 启动 / 停止顺序

### 启动（开机后）
1. 启动 Docker Desktop（Nexent 11 个容器 `restart=always` 会自动起来；`docker ps | grep nexent` 确认）。
2. 启动 Ollama（若未自启）：WMI detached 启动 `Ollama serve`（环境变量 `OLLAMA_HOST=0.0.0.0:11434`、`OLLAMA_KEEP_ALIVE=30m`），验证 `curl http://127.0.0.1:11434/api/tags`。
3. 启动本地栈：仓库根目录 `start.bat`（或 `.venv\Scripts\python.exe -X utf8 deploy\scripts\dev_servers.py start`）；验证 8000/8765。
4. 平台：浏览器 `http://localhost:3000` 登录。

### 停止
- 本地栈：`stop.bat`（或 `dev_servers.py stop`）。
- Nexent：`docker compose -f <nexent>/deploy/docker/compose/docker-compose.yml stop` 或直接关 Docker Desktop。
- Ollama：任务管理器结束 `ollama.exe`。

## 6. 常驻进程的正确启动方式（重要）

ops_bash 的作业生命周期会杀掉子进程。常驻服务请用 **WMI detached + `.cmd` 包装器**：

```powershell
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine='cmd /c C:\path\to\script.cmd'}
```

示例：`scripts/mcp_serve.cmd`（MCP，`MCP_TRANSPORT=sse`、`MCP_DISABLE_DNS_REBINDING=1`、`MAINTGRAPH_API=http://127.0.0.1:8000`，日志 `logs/mcp.log|.err`）。
本地栈可用 `scripts/launch_daemons.py`（内部同样用 detached 方式）。

## 7. 平台数据库

- PG 容器：`nexent-postgresql`，库 `nexent`，用户 `root`，端口 5434。
- 恢复：`docker exec -i nexent-postgresql psql -U root -d nexent < 03_platform/nexent_pg_dump.sql`
- 备份：`docker exec nexent-postgresql pg_dump -U root -d nexent --no-owner > backup.sql`
- 平台资产也可用脚本重建（幂等）：`scripts/nexent_create_agents.py`（模型 + 技能 + Agent），`scripts/nexent_update_agents.py`（按 md 更新并 republish）。

## 8. 账号与密钥

| 项 | 值 | 备注 |
| --- | --- | --- |
| Nexent 超管 | `suadmin@nexent.com` / `<本地演示口令，未入仓>` | 平台默认，本机私有；对外前必改 |
| 平台 API | `POST /api/user/signin` → JWT | 所有 `/api/*` 带 `Authorization: Bearer <token>` |
| Ollama | `api_key` 任意（平台填 `ollama`） | 本机无鉴权 |
| 代码仓库 | GitHub `Mingri096/maintgraph-ai`、AtomGit `Ming_Ri_L/maintgraph-ai` | 本地 `main` 已推送 HEAD `9dae9b8` |
| Windows 管理员 | 由用户本人掌握 | 不在交接包内 |

## 9. 磁盘清理建议

- `01_project/maintgraph-ai/tools/`（1.3GB 安装包：DockerDesktopInstaller.exe、wsl.msixbundle）——如果不需要离线重装，可删。
- `logs/`（约 0.5MB）可清。
- 若要再拉/重建 Nexent 镜像，预留 ≥25GB。
