"""一键冒烟：清库 -> 起服务 -> 等健康检查 -> 跑 smoke_test.py -> 停服务。

用法（在 knowledge-service 目录）：
    ../.venv/Scripts/python.exe scripts/run_smoke.py
"""
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

SERVICE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = SERVICE_DIR.parent
DB_PATH = REPO_DIR / "data" / "maintgraph.db"
PY = REPO_DIR / ".venv" / "Scripts" / "python.exe"
BASE = "http://127.0.0.1:8000"


def wait_healthz(timeout_s: float = 60.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE}/api/v1/healthz", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def main() -> int:
    if DB_PATH.exists():
        DB_PATH.unlink()
        print("[setup] removed", DB_PATH)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    server = subprocess.Popen(
        [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(SERVICE_DIR), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    try:
        if not wait_healthz():
            print("[error] server did not become healthy")
            out = server.stdout.read() if server.stdout else ""
            print(out[-4000:])
            return 2
        print("[setup] server healthy")
        rc = subprocess.run(
            [str(PY), str(SERVICE_DIR / "scripts" / "smoke_test.py")],
            cwd=str(SERVICE_DIR), env=env,
        ).returncode
        print("[smoke] rc =", rc)
        return rc
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()
        print("[setup] server stopped")


if __name__ == "__main__":
    sys.exit(main())
