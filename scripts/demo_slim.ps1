# 演示瘦身：平台起来后，停掉 3 个非核心容器，降低内存占用（可随时再启）
# 用法：普通 PowerShell 执行  scripts\demo_slim.ps1
$ErrorActionPreference = "Continue"
$targets = @("nexent-data-process", "nexent-runtime-sandbox", "nexent-ops")
foreach ($c in $targets) {
    docker stop $c 2>$null | Out-Null
    Write-Output "stopped $c (需要时: docker start $c)"
}
$running = docker ps --format '{{.Names}}' 2>$null
Write-Output ("running containers: " + ($running | Measure-Object).Count)
$os = Get-CimInstance Win32_OperatingSystem
Write-Output ("RAM: free={0} GB / total={1} GB" -f [math]::Round($os.FreePhysicalMemory / 1MB, 1), [math]::Round($os.TotalVisibleMemorySize / 1MB, 1))
docker stats --no-stream --format "table {{.Name}}`t{{.MemUsage}}" 2>$null | Select-Object -First 12
