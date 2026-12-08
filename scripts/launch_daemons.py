"""把演示服务以“完全脱离”的方式后台拉起（供 SSH 隧道暴露给 Nexent 云端）。

用法: .venv\\Scripts\\python.exe scripts\\launch_daemons.py
- 启动 knowledge-service :8000 与 MCP SSE :8765（DETACHED_PROCESS，不受当前终端影响）
- 启动 SSH 反向隧道（localhost.run），读取公网地址并打印
- 脚本本身很快退出，服务继续常驻
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = ROOT / ".venv" / "Scripts" / "python.exe"
LOGS = ROOT / "logs"
SSH = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "OpenSSH" / "ssh.exe"

DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def _popen(args: list[str], cwd: Path, env: dict[str, str], log_name: str) -> subprocess.Popen:
    LOGS.mkdir(parents=True, exist_ok=True)
    out = open(LOGS / log_name, "ab", buffering=0)
    err = open(LOGS / (log_name + ".err"), "ab", buffering=0)
    return subprocess.Popen(
        args, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
        stdout=out, stderr=err, creationflags=DETACHED,
        close_fds=True,
    )


def main() -> int:
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    api = _popen([str(PY), "-X", "utf8", "-m", "uvicorn", "app.main:app",
                  "--host", "127.0.0.1", "--port", "8000"],
                 ROOT / "knowledge-service", env, "api.log")
    mcp_env = {**env, "MAINTGRAPH_API": "http://127.0.0.1:8000",
               "MCP_TRANSPORT": "sse", "MCP_PORT": "8765", "MCP_HOST": "127.0.0.1",
               "MCP_DISABLE_DNS_REBINDING": "1"}
    mcp = _popen([str(PY), "-X", "utf8", "mcp-server/server.py"], ROOT, mcp_env, "mcp.log")
    print(f"API pid={api.pid}  MCP pid={mcp.pid}")
    time.sleep(6)

    tunnel_log = LOGS / "tunnel.log"
    if tunnel_log.exists():
        tunnel_log.write_text("", encoding="utf-8")
    ssh = _popen([str(SSH), "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=NUL",
                  "-o", "ServerAliveInterval=30", "-o", "ExitOnForwardFailure=yes",
                  "-R", "80:127.0.0.1:8765", "nokey@localhost.run"], ROOT, env, "tunnel.log")

    url = None
    for _ in range(20):
        time.sleep(1)
        if tunnel_log.exists():
            text = tunnel_log.read_text(encoding="utf-8", errors="ignore")
            for line in text.splitlines():
                if line.endswith(".lhr.life") and " " not in line.strip():
                    url = "https://" + line.strip()
            if url is None:
                import re
                m = re.search(r"https://([a-z0-9]+\.lhr\.life)", text)
                if m:
                    url = "https://" + m.group(1)
        if url:
            break
    print(f"SSH pid={ssh.pid}")
    print(f"TUNNEL_URL={url or ''}")
    if url:
        print(f"MCP_SSE_URL={url}/sse")
    return 0 if url else 2


if __name__ == "__main__":
    sys.exit(main())
