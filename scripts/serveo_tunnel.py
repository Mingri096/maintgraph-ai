"""启动 serveo.net 免费 SSH 反向隧道，打印公网地址（后台常驻）。"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "logs"
SSH = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh.exe"
DETACHED = 0x00000008 | 0x00000200

# 清理旧的 ssh
subprocess.run(["powershell", "-NoProfile", "-Command",
                "Get-Process ssh -ErrorAction SilentlyContinue | Stop-Process -Force"],
               capture_output=True)
time.sleep(2)

LOGS.mkdir(parents=True, exist_ok=True)
out = open(LOGS / "serveo.log", "ab", buffering=0)
err = open(LOGS / "serveo.log.err", "ab", buffering=0)
proc = subprocess.Popen(
    [str(SSH), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
     "-o", "ServerAliveInterval=30", "-o", "ExitOnForwardFailure=yes",
     "-R", "80:127.0.0.1:8765", "serveo.net"],
    cwd=str(ROOT), stdin=subprocess.DEVNULL, stdout=out, stderr=err,
    creationflags=DETACHED, close_fds=True,
)
print(f"ssh pid={proc.pid}")
url = ""
for _ in range(25):
    time.sleep(1)
    text = (LOGS / "serveo.log").read_text(encoding="utf-8", errors="ignore") + \
           (LOGS / "serveo.log.err").read_text(encoding="utf-8", errors="ignore")
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    m = re.search(r"https://[a-z0-9-]+\.serveousercontent\.com", text)
    if m:
        url = m.group(0)
        break
print(f"SERVEO_URL={url}")
print(f"MCP_SSE_URL={url}/sse" if url else "")
sys.exit(0 if url else 2)
