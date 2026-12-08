$Root = "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai"
$Log = Join-Path $Root "logs\wsl_winget.log"
function Log([string]$m) { "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $m | Out-File -FilePath $Log -Append -Encoding utf8 }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
Log "=== wsl_winget start admin=$admin ==="
if (-not $admin) { Log "not admin"; exit 2 }
$env:WINGET_DISABLE_INTERACTIVITY="1"
$o = & winget.exe install --id Microsoft.WSL -e --silent --accept-source-agreements --accept-package-agreements 2>&1 | Out-String
Log ("winget Microsoft.WSL rc=" + $LASTEXITCODE)
foreach ($line in ($o -split "`n")) { if ($line.Trim()) { Log ("winget> " + $line.Trim()) } }
$o = & wsl.exe --version 2>&1 | Out-String
Log ("wsl --version rc=" + $LASTEXITCODE + " | " + (($o -replace "`0","") -replace "`r","").Trim())
$o = & wsl.exe --status 2>&1 | Out-String
Log ("wsl --status | " + (($o -replace "`0","") -replace "`r","").Trim())
Log "=== wsl_winget done ==="
