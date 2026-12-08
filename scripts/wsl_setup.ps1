$Log = "C:\Users\mingr\Documents\deepseek-harness\default-workspace\jvzhilian\maintgraph-ai\logs\wsl_setup.log"
function Log([string]$m) { "{0} {1}" -f (Get-Date -Format "HH:mm:ss"), $m | Out-File -FilePath $Log -Append -Encoding utf8 }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltinRole]::Administrator)
Log "=== wsl_setup start admin=$admin user=$([Security.Principal.WindowsIdentity]::GetCurrent().Name) ==="
if (-not $admin) { Log "not admin"; exit 2 }
$o = & wsl.exe --install --no-distribution 2>&1 | Out-String
Log ("wsl --install rc=" + $LASTEXITCODE + " | " + ($o -replace "`0","").Trim())
$o = & wsl.exe --update 2>&1 | Out-String
Log ("wsl --update rc=" + $LASTEXITCODE + " | " + ($o -replace "`0","").Trim())
$o = & wsl.exe --version 2>&1 | Out-String
Log ("wsl --version rc=" + $LASTEXITCODE + " | " + ($o -replace "`0","").Trim())
$o = & wsl.exe --status 2>&1 | Out-String
Log ("wsl --status | " + ($o -replace "`0","").Trim())
Log "=== wsl_setup done ==="
