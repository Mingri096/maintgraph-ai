"""本地端到端自测：拉起 knowledge-service(uvicorn) 与 mcp-server(SSE)，跑两套冒烟，随后清理进程。

用法（仓库根目录）：
    .venv/Scripts/python.exe -X utf8 scripts/e2e_local.py
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PY = str(Path(sys.executable))


def wait_http(url: str, timeout: float = 30.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


def main() -> int:
    api_up = wait_http("http://127.0.0.1:8000/api/v1/healthz", timeout=1) or port_open(8000)
    procs: list[subprocess.Popen] = []
    if not api_up:
        print("[e2e] starting knowledge-service on :8000 ...")
        procs.append(subprocess.Popen(
            [PY, "-X", "utf8", "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(REPO / "knowledge-service"),
        ))
    if not port_open(8765):
        print("[e2e] starting mcp-server (SSE) on :8765 ...")
        env = dict(os.environ, MAINTGRAPH_API="http://127.0.0.1:8000", MCP_TRANSPORT="sse", MCP_PORT="8765")
        procs.append(subprocess.Popen([PY, "-X", "utf8", "server.py"], cwd=str(REPO / "mcp-server"), env=env))

    try:
        ok_api = wait_http("http://127.0.0.1:8000/api/v1/healthz")
        ok_mcp = port_open(8765) or wait_http("http://127.0.0.1:8765/sse")
        print(f"[e2e] knowledge-service healthz={ok_api}  mcp-sse={ok_mcp}")
        if not (ok_api and ok_mcp):
            return 1

        def run_script(rel: str) -> int:
            r = subprocess.run([PY, "-X", "utf8", str(REPO / rel)], capture_output=True, text=True, timeout=180)
            print((r.stdout or "").rstrip())
            if r.returncode != 0:
                print((r.stderr or "").rstrip()[-2000:])
            return r.returncode

        rc1 = run_script("knowledge-service/scripts/smoke_api.py")
        print(f"[e2e] smoke_api rc={rc1}")
        rc2 = run_script("knowledge-service/scripts/smoke_mcp_sse.py")
        print(f"[e2e] smoke_mcp_sse rc={rc2}")

        return 0 if rc1 == 0 and rc2 == 0 else 1
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    raise SystemExit(main())
