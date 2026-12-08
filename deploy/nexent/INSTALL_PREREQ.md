# 给管理员的一页纸：安装 WSL2 + Docker Desktop（本机自建 Nexent 前置）

> 背景：本机当前登录账号**不是管理员**（`IsInRole=False`），UAC 开启在“安全桌面”，普通会话无法弹出授权框。
> 目标：装好 Docker Desktop 后，由项目侧（我）继续部署开源版 Nexent（Supabase + Elasticsearch + nexent 全家桶）。
> 预计：安装 10~15 分钟 + 重启 1 次；Docker Desktop 约 580MB，Nexent 镜像约 10~15GB。

## 0. 前置检查

- Windows 11（本机 10.0.26300 满足）；内存 ≥ 8GB（建议 16GB）；磁盘剩余 ≥ 20GB（本机 63GB，够用）。
- 需要**管理员权限**执行下面第 1~2 步。

## 1. 启用 WSL2 与虚拟机平台（管理员 PowerShell）

```powershell
dism.exe /Online /Enable-Feature /FeatureName:Microsoft-Windows-Subsystem-Linux /All /NoRestart
dism.exe /Online /Enable-Feature /FeatureName:VirtualMachinePlatform /All /NoRestart
```

或等价命令：

```powershell
wsl --install --no-distribution
```

## 2. 安装 Docker Desktop（管理员 PowerShell，静默）

方式 A：winget（推荐，自动下载官方安装包）

```powershell
winget install --id Docker.DockerDesktop -e --silent --accept-source-agreements --accept-package-agreements
```

方式 B：手动安装包（本机已下载在下面路径；若失效用方式 A）

```powershell
& "C:\Users\mingr\AppData\Local\Temp\WinGet\Docker.DockerDesktop.4.102.0\Docker Desktop Installer.exe" install --quiet --accept-license --backend=wsl-2
```

方式 C：官方下载页 https://www.docker.com/products/docker-desktop/

## 3. 重启电脑

上面两项安装后 **必须重启一次**，WSL2 才生效。

## 4. 重启后验证（普通 PowerShell 即可）

```powershell
docker version
docker compose version
```

看到 `Client: Docker Engine` 与 `Server: Docker Engine` 两段都正常即成功。
若报 `cannot connect to the Docker daemon`，打开“Docker Desktop”桌面应用，等鲸鱼图标变绿再试。

## 5. 装好后告诉我

回来在对话里说一句“Docker 装好了”，我负责：

1. 拉取 Nexent 部署包并按国内镜像源配置 `.env`；
2. `docker compose` 起 Supabase / Elasticsearch / nexent 各服务；
3. 在 Nexent 控制台注册 MCP（SSE）→ 建 5 个 Agent → 传 5 个 Skill；
4. 跑 8 条验收并截图存档到 `docs/evidence/nexent/`。

## 6. 备选（如果管理员不方便装 Docker）

- **换一台已装 Docker 的机器**：我把 `deploy/nexent/` 资产 + 本仓库打成 zip，你在那台机器上按 `deploy/nexent/README.md` 起栈即可。
- **不部署平台**：本机 8 条验收已 8/8 通过，可直接演示/录屏，平台部分用文档 + 截图说明。
