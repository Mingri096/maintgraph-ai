# 以管理员身份运行：启用 WSL2 组件 + 静默安装 Docker Desktop
$Root = "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai"
$Log  = Join-Path $Root "logs\docker_install.log"
function Log([string]$m) { "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $m | Out-File -FilePath $Log -Append -Encoding utf8 }
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
Log "=== elevated_install start user=$([Security.Principal.WindowsIdentity]::GetCurrent().Name) admin=$isAdmin ==="
if (-not $isAdmin) { Log "NOT ADMIN - abort"; exit 2 }

# 0) 清理卡住的 winget / msiexec
Get-Process winget,msiexec -ErrorAction SilentlyContinue | Where-Object { $_.Id -ne $PID } | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep 2

# 1) 启用 WSL2 相关 Windows 功能
$features = @("Microsoft-Windows-Subsystem-Linux","VirtualMachinePlatform")
foreach ($f in $features) {
  $r = & dism.exe /Online /Enable-Feature /FeatureName:$f /All /NoRestart 2>&1 | Out-String
  Log ("dism $f rc=" + $LASTEXITCODE)
  Log ("dism $f out-tail: " + (($r -split "`n" | Select-Object -Last 3) -join " | "))
}
& wsl.exe --set-default-version 2 2>&1 | ForEach-Object { Log ("wsl-setver> " + $_) }

# 2) 静默安装 Docker Desktop
$installer = Join-Path $Root "tools\DockerDesktopInstaller.exe"
if (-not (Test-Path $installer)) { Log "installer missing: $installer"; exit 3 }
$p = Start-Process -FilePath $installer -ArgumentList @("install","--quiet","--accept-license","--backend=wsl-2") -Wait -PassThru
Log ("installer exit code=" + $p.ExitCode)

# 3) 结果
Log ("DockerDesktopExe exists: " + (Test-Path 'C:\Program Files\Docker\Docker\Docker Desktop.exe'))
if (Test-Path 'C:\Program Files\Docker\Docker\resources\bin\docker.exe') {
    Log ("docker version: " + (& 'C:\Program Files\Docker\Docker\resources\bin\docker.exe' --version 2>&1 | Out-String).Trim())
}
Log "=== elevated_install done ==="
