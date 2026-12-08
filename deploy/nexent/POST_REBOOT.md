# 重启后继续：装 WSL2 内核 + 起 Docker + 拉起本地服务

> Docker Desktop 已安装（29.10.1 CLI 在 `C:\Program Files\Docker\Docker\resources\bin\docker.exe`）。
> 两个 Windows 功能已启用（DISM 返回 3010 = 需要重启）：`Microsoft-Windows-Subsystem-Linux`、`VirtualMachinePlatform`。
> **必须重启一次**，之后 WSL2 内核才会生效，Docker Desktop 才能起引擎。

## 重启后按顺序执行

### 第 1 步：安装 WSL2 内核（需要一次 UAC 授权）

在**普通 PowerShell** 里执行下面命令，弹出 UAC 时点“是”：

```powershell
Start-Process powershell -Verb RunAs -ArgumentList @(
  '-NoProfile','-ExecutionPolicy','Bypass','-Command',
  'wsl.exe --install --no-distribution; wsl.exe --update; pause'
)
```

或者直接双击仓库里的 `scripts/post_reboot.ps1`（它会自己申请提权）。

### 第 2 步：启动 Docker Desktop

```powershell
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
```

等 1~2 分钟，任务栏鲸鱼图标不再动画、变绿即可。验证：

```powershell
& "C:\Program Files\Docker\Docker\resources\bin\docker.exe" version
& "C:\Program Files\Docker\Docker\resources\bin\docker.exe" compose version
```

`Server: Docker Engine` 那一段出现 = 成功。

### 第 3 步：恢复本地知识与 MCP 服务（可选，演示前需要）

```powershell
cd C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai
python scripts/launch_daemons.py
python scripts/serveo_tunnel.py
```

### 第 4 步：回来告诉我

在 DSH 对话里说一句 **“重启好了”** 或 **“Docker 起来了”**，我接着做：

1. 拉取 Nexent 开源版部署包（国内镜像源已确认：`ccr.ccs.tencentyun.com/nexent-hub/*`、`elastic.m.daocloud.io/*`）
2. 配 `.env` 并 `docker compose up -d` 起 Supabase / Elasticsearch / Redis / MinIO / nexent 各服务
3. 在 Nexent 控制台注册 MCP（SSE 公网地址）→ 建 5 个 Agent → 传 5 个 Skill
4. 跑 8 条验收并存证到 `docs/evidence/nexent/`

## 故障排查

| 现象 | 处理 |
| --- | --- |
| Docker 仍报 “WSL not installed” | 未重启或 WSL 内核没装上：重跑第 1 步，确认 `wsl --status` 显示默认版本 2 |
| `docker info` 报 “Docker Desktop is unable to start” | 查看 `%LOCALAPPDATA%\Docker\log\host\*.log`；常见原因是 BIOS 未开虚拟化（VT-x/SVM） |
| `wsl --install` 报 0x80370102 | 需在 BIOS 开启虚拟化，或 `bcdedit /set hypervisorlaunchtype auto`（管理员） |
