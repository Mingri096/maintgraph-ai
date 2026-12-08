# 重启后一键恢复：装 WSL2 内核 + 启动 Docker Desktop + 拉起本地服务
# 用法：普通 PowerShell 执行本脚本（会请求一次 UAC 授权）

$Root = "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai"
$Log  = Join-Path $Root "logs\post_reboot.log"
New-Item -ItemType Directory -Force -Path (Split-Path $Log) | Out-Null
function Log([string]$m) { "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $m | Out-File -FilePath $Log -Append -Encoding utf8 }

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
if (-not $isAdmin) {
    Log "not elevated; requesting UAC"
    Start-Process powershell -Verb RunAs -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $PSCommandPath)
    Write-Host "已发起 UAC 授权请求，请在弹窗中点【是】；脚本会在管理员窗口中继续执行。"
    Start-Sleep 3
    exit 0
}

Log "=== elevated post_reboot start ==="
# 1) 安装/更新 WSL2 内核（无 Ubuntu 发行版，Docker Desktop 自带 docker-desktop）
$w = & wsl.exe --install --no-distribution 2>&1 | Out-String
Log ("wsl --install rc=" + $LASTEXITCODE + " out=" + $w.Trim())
$w = & wsl.exe --update 2>&1 | Out-String
Log ("wsl --update rc=" + $LASTEXITCODE + " out=" + $w.Trim())
$st = & wsl.exe --status 2>&1 | Out-String
Log ("wsl --status: " + $st.Trim())
$v = & wsl.exe --list --verbose 2>&1 | Out-String
Log ("wsl -l -v: " + $v.Trim())

# 2) 启动 Docker Desktop（以当前登录用户会话，本脚本已是管理员，需转回普通用户启动）
$dockerExe = "C:\Program Files\Docker\Docker\Docker Desktop.exe"
if (Test-Path $dockerExe) {
    Log "starting Docker Desktop as interactive user"
    $cmd = "Start-Process '$dockerExe'"
    & schtasks.exe /create /tn "JvzStartDockerDesktop" /tr "powershell.exe -NoProfile -Command `"$cmd`"" /sc ONCE /st 00:00 /ru "$env:USERNAME" /f 2>&1 | Out-Null
    & schtasks.exe /run /tn "JvzStartDockerDesktop" 2>&1 | Out-Null
    & schtasks.exe /delete /tn "JvzStartDockerDesktop" /f 2>&1 | Out-Null
} else {
    Log "Docker Desktop exe not found"
}

# 3) 等待引擎
$bin = "C:\Program Files\Docker\Docker\resources\bin\docker.exe"
$up = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep 10
    if (Test-Path $bin) {
        $info = & $bin info --format "{{.ServerVersion}}" 2>&1 | Out-String
        Log ("poll#$i docker info -> " + $info.Trim())
        if ($info -notmatch "unable to start" -and $info -notmatch "failed to connect" -and $info.Trim()) { $up = $true; break }
    }
}
Log ("engine up: " + $up)

# 4) 起本地知识服务 + MCP + 隧道（用普通用户身份，后台常驻）
if (Test-Path (Join-Path $Root "scripts\launch_daemons.py")) {
    Log "starting local daemons"
    & python (Join-Path $Root "scripts\launch_daemons.py") 2>&1 | ForEach-Object { Log ("daemons> " + $_) }
}
Log "=== post_reboot done ==="
