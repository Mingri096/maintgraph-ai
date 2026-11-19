"""机维智链 MaintGraph AI - 本地开发服务管理（Windows）

用法：
    python deploy/scripts/dev_servers.py start    # 后台启动知识服务(8000) + 前端(5173)，等待就绪
    python deploy/scripts/dev_servers.py stop     # 停止两个服务
    python deploy/scripts/dev_servers.py status   # 查看状态与地址

说明：
    - 只用于本地演示（Windows、单机）；生产部署见 README 的 Docker/部署章节。
    - 服务以 DETACHED 方式启动，关闭终端不影响；日志写到 logs/。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
API_DIR = ROOT / "knowledge-service"
WEB_DIR = ROOT / "frontend"
PY = ROOT / ".venv" / "Scripts" / "python.exe"
LOGS = ROOT / "logs"
RUN = ROOT / ".run"
DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
FLAGS = DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP

API_URL = "http://127.0.0.1:8000/api/v1/healthz"
WEB_URL = "http://127.0.0.1:5173/"


def wait_http(url: str, timeout: float = 60.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.7)
    return False


def read_pid(name: str) -> int | None:
    p = RUN / f"{name}.pid"
    if not p.exists():
        return None
    try:
        return int(p.read_text().strip())
    except Exception:
        return None


def alive(pid: int | None) -> bool:
    if not pid:
        return False
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True)
    return str(pid) in (out.stdout or "")


def start() -> int:
    if not PY.exists():
        print(f"[错误] 找不到 Python 虚拟环境：{PY}")
        print("请先执行：python -m venv .venv && .venv/Scripts/python.exe -m pip install -r knowledge-service/requirements.txt")
        return 2
    LOGS.mkdir(exist_ok=True)
    RUN.mkdir(exist_ok=True)

    if alive(read_pid("api")) and wait_http(API_URL, 2):
        print("[跳过] 知识服务已在运行：http://127.0.0.1:8000")
    else:
        log = open(LOGS / "api.log", "a", encoding="utf-8")
        p = subprocess.Popen(
            [str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=str(API_DIR), stdout=log, stderr=subprocess.STDOUT,
            creationflags=FLAGS, close_fds=True,
        )
        (RUN / "api.pid").write_text(str(p.pid))
        print(f"[启动] 知识服务 pid={p.pid}，等待就绪…")
        if not wait_http(API_URL, 60):
            print("[错误] 知识服务未在 60s 内就绪，查看 logs/api.log")
            return 3
        print("[就绪] 知识服务 http://127.0.0.1:8000  (文档 /api/v1/meta)")

    node = shutil.which("node")
    if not node:
        print("[错误] 找不到 node，请安装 Node.js 20+")
        return 2
    if alive(read_pid("web")) and wait_http(WEB_URL, 2):
        print("[跳过] 前端已在运行：http://127.0.0.1:5173")
    else:
        log = open(LOGS / "web.log", "a", encoding="utf-8")
        p = subprocess.Popen(
            [node, "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
            cwd=str(WEB_DIR), stdout=log, stderr=subprocess.STDOUT,
            creationflags=FLAGS, close_fds=True,
        )
        (RUN / "web.pid").write_text(str(p.pid))
        print(f"[启动] 前端 pid={p.pid}，等待就绪…")
        if not wait_http(WEB_URL, 60):
            print("[错误] 前端未在 60s 内就绪，查看 logs/web.log")
            return 3
        print("[就绪] 前端 http://127.0.0.1:5173")

    print()
    print("=" * 58)
    print("  机维智链 MaintGraph AI 已启动")
    print("  打开浏览器访问：http://127.0.0.1:5173")
    print("  知识服务 API：http://127.0.0.1:8000/api/v1/meta")
    print("  停止服务：deploy\\scripts\\dev_servers.py stop（或 stop.bat）")
    print("  ⚠ AI 辅助，不替代规程；数据为合成演示数据")
    print("=" * 58)
    return 0


def stop() -> int:
    for name in ("web", "api"):
        pid = read_pid(name)
        if not pid:
            print(f"[跳过] {name}: 无 pid 记录")
            continue
        if not alive(pid):
            print(f"[跳过] {name}: 进程 {pid} 已不存在")
            continue
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        print(f"[停止] {name} pid={pid}")
    return 0


def status() -> int:
    for name, url in (("api", API_URL), ("web", WEB_URL)):
        pid = read_pid(name)
        ok = wait_http(url, 2)
        print(f"{name:4s} pid={pid or '-':>7} alive={alive(pid)!s:5s} http_ok={ok}  {url}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="MaintGraph AI dev servers")
    ap.add_argument("action", choices=["start", "stop", "status"])
    args = ap.parse_args()
    return {"start": start, "stop": stop, "status": status}[args.action]()


if __name__ == "__main__":
    sys.exit(main())
