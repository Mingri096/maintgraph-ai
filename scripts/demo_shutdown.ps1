# 演示结束：停止 Docker(WSL) 与 Ollama，立即释放内存（下次用 post_reboot.ps1 再拉起）
# 用法：普通 PowerShell 执行  scripts\demo_shutdown.ps1
$ErrorActionPreference = "Continue"
wsl --shutdown 2>$null
Get-Process ollama -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 3
$os = Get-CimInstance Win32_OperatingSystem
Write-Output ("RAM: free={0} GB / total={1} GB" -f [math]::Round($os.FreePhysicalMemory / 1MB, 1), [math]::Round($os.TotalVisibleMemorySize / 1MB, 1))
Write-Output "Docker(WSL) 与 Ollama 已停止；平台下次启动用 scripts\post_reboot.ps1（需 UAC）。"
