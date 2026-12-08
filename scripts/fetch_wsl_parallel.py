"""多线程分段下载 WSL 3.0.5 msixbundle —— v2 可断点续传版。

单线程直连 GitHub 约 40KB/s，16 线程分段可到 0.5~2.7MB/s。
v2 改进：已完成分块记入状态文件，重启后只补缺失分块；单块失败无限重试并在
GitHub 直连 / ghfast.top 镜像之间轮换，不再整进程崩溃。

用法：.venv/Scripts/python.exe scripts/fetch_wsl_parallel.py [--verify-only]
"""
import hashlib
import json
import os
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "https://github.com/microsoft/WSL/releases/download/3.0.5/Microsoft.WSL_3.0.5.0_x64_ARM64.msixbundle"
SOURCES = [
    BASE,
    "https://ghfast.top/" + BASE,
    "https://ghproxy.net/" + BASE,
]
DEST = os.path.join(ROOT, "tools", "wsl.msixbundle")
STATE = os.path.join(ROOT, "tools", "wsl_download_state.json")
LOG = os.path.join(ROOT, "logs", "wsl_download.log")
EXPECTED_SHA256 = "98cb1219de93ceb8ec59ee136f7019f6f2078f23d61d04540e6db546a52b93a5"
EXPECTED_SIZE = 712442507
THREADS = 16
CHUNK = 4 * 1024 * 1024

os.makedirs(os.path.dirname(LOG), exist_ok=True)
_lock = threading.Lock()
progress = {"done": 0, "total": EXPECTED_SIZE, "start": time.time()}


def log(msg):
    line = "{} {}\n".format(time.strftime("%H:%M:%S"), msg)
    with _lock:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)


def load_state():
    if os.path.exists(STATE):
        try:
            with open(STATE, encoding="utf-8") as f:
                st = json.load(f)
            if st.get("total") == EXPECTED_SIZE:
                return st
        except Exception:  # noqa: BLE001
            pass
    return {"total": EXPECTED_SIZE, "done": [], "chunks": (EXPECTED_SIZE + CHUNK - 1) // CHUNK}


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f)
    os.replace(tmp, STATE)


def head_size():
    req = urllib.request.Request(BASE, method="HEAD", headers={"User-Agent": "wsl-fetcher/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return int(r.headers["Content-Length"])


def fetch_range(start, end, idx):
    """无限重试，源轮换。成功返回 chunk id。"""
    attempt = 0
    while True:
        url = SOURCES[attempt % len(SOURCES)]
        attempt += 1
        try:
            req = urllib.request.Request(
                url,
                headers={"Range": "bytes={}-{}".format(start, end), "User-Agent": "wsl-fetcher/1.0"},
            )
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            expected = end - start + 1
            if len(data) != expected:
                raise IOError("short read {} != {}".format(len(data), expected))
            with open(DEST, "r+b") as f:
                f.seek(start)
                f.write(data)
            with _lock:
                progress["done"] += len(data)
            return idx
        except Exception as exc:  # noqa: BLE001
            log("chunk {} attempt {} [{}] failed: {}".format(idx, attempt, url.split("/")[2], str(exc)[:120]))
            if attempt > 30:
                time.sleep(60)
            else:
                time.sleep(min(3 + attempt * 2, 25))


def monitor(stop_event):
    last = 0
    while not stop_event.is_set():
        time.sleep(15)
        done = progress["done"]
        delta = done - last
        last = done
        pct = done / progress["total"] * 100 if progress["total"] else 0
        speed = delta / 15.0 / 1024
        log("progress {:.1f}% ({:.1f}MB/{:.1f}MB) {:.0f}KB/s".format(pct, done / 1e6, progress["total"] / 1e6, speed))


def verify():
    log("verifying sha256 ({} bytes) ...".format(os.path.getsize(DEST) if os.path.exists(DEST) else -1))
    h = hashlib.sha256()
    with open(DEST, "rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    digest = h.hexdigest()
    if digest.lower() == EXPECTED_SHA256.lower():
        log("SHA256 OK: " + digest)
        log("FETCH_DONE_OK")
        return True
    log("SHA256 MISMATCH: got {} expected {}".format(digest, EXPECTED_SHA256))
    log("FETCH_DONE_BAD")
    return False


def main():
    verify_only = "--verify-only" in sys.argv
    if verify_only:
        verify()
        return
    st = load_state()
    start_ts = time.time()
    log("=== fetch v2 start; done chunks {}/{} ===".format(len(st["done"]), st["chunks"]))

    if os.path.exists(DEST) and os.path.getsize(DEST) != EXPECTED_SIZE:
        log("file size mismatch, re-preallocating")
        os.remove(DEST)
    if not os.path.exists(DEST):
        with open(DEST, "wb") as f:
            f.seek(EXPECTED_SIZE - 1)
            f.write(b"\0")

    n_chunks = st["chunks"]
    done_set = set(st["done"])
    progress["done"] = len(done_set) * CHUNK
    progress["total"] = EXPECTED_SIZE

    ranges = []
    for i in range(n_chunks):
        if i in done_set:
            continue
        s = i * CHUNK
        e = min(s + CHUNK - 1, EXPECTED_SIZE - 1)
        ranges.append((s, e, i))
    log("{} missing chunks to fetch".format(len(ranges)))

    stop_event = threading.Event()
    mon = threading.Thread(target=monitor, args=(stop_event,), daemon=True)
    mon.start()

    from concurrent.futures import ThreadPoolExecutor, as_completed

    completed = []

    def worker(s, e, i):
        cid = fetch_range(s, e, i)
        with _lock:
            completed.append(cid)
            st["done"].append(cid)
            if len(completed) % 5 == 0:
                save_state(st)
        return cid

    t0 = time.time()
    try:
        with ThreadPoolExecutor(max_workers=THREADS) as pool:
            futures = [pool.submit(worker, s, e, i) for (s, e, i) in ranges]
            for fut in as_completed(futures):
                fut.result()
    finally:
        stop_event.set()
        save_state(st)

    log("fetch loop finished in {:.0f}s; verifying".format(time.time() - t0))
    ok = verify()
    if not ok and ("--retry-bad" in sys.argv):
        # 删掉状态重新下（简单兜底）
        if os.path.exists(STATE):
            os.remove(STATE)
        log("state cleared; rerun to refetch")
    log("elapsed {:.1f} min".format((time.time() - start_ts) / 60))


if __name__ == "__main__":
    main()
