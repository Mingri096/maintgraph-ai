"""多线程分段下载 WSL 3.0.5 msixbundle（GitHub 单线程约 40KB/s，多线程聚合约 400KB/s+）。

用法：.venv/Scripts/python.exe scripts/fetch_wsl_parallel.py
输出：tools/wsl.msixbundle + logs/wsl_download.log
"""
import os
import sys
import time
import hashlib
import threading
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "https://github.com/microsoft/WSL/releases/download/3.0.5/Microsoft.WSL_3.0.5.0_x64_ARM64.msixbundle"
DEST = os.path.join(ROOT, "tools", "wsl.msixbundle")
LOG = os.path.join(ROOT, "logs", "wsl_download.log")
EXPECTED_SHA256 = "98cb1219de93ceb8ec59ee136f7019f6f2078f23d61d04540e6db546a52b93a5"
THREADS = 16
CHUNK = 4 * 1024 * 1024

os.makedirs(os.path.dirname(LOG), exist_ok=True)
_lock = threading.Lock()


def log(msg):
    line = "{} {}\n".format(time.strftime("%H:%M:%S"), msg)
    with _lock:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(line)


def head_size():
    req = urllib.request.Request(URL, method="HEAD", headers={"User-Agent": "wsl-fetcher/1.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
        return int(r.headers["Content-Length"])


def fetch_range(start, end, idx):
    last_err = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(
                URL, headers={"Range": "bytes={}-{}".format(start, end), "User-Agent": "wsl-fetcher/1.0"}
            )
            with urllib.request.urlopen(req, timeout=180) as r:
                data = r.read()
            expected = end - start + 1
            if len(data) != expected:
                raise IOError("short read {} != {}".format(len(data), expected))
            with open(DEST, "r+b") as f:
                f.seek(start)
                f.write(data)
            with _lock:
                progress["done"] += len(data)
            return len(data)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            log("chunk {} attempt {} failed: {}".format(idx, attempt + 1, exc))
            time.sleep(3 + attempt * 2)
    raise RuntimeError("chunk {} permanently failed: {}".format(idx, last_err))


progress = {"done": 0, "total": 0}


def monitor(stop_event):
    last = 0
    while not stop_event.is_set():
        time.sleep(15)
        done = progress["done"]
        total = progress["total"] or 1
        delta = done - last
        last = done
        speed = delta / 15.0 / 1024
        pct = done / total * 100
        log("progress {:.1f}% ({:.1f}MB/{:.1f}MB) {:.0f}KB/s".format(pct, done / 1e6, total / 1e6, speed))


def main():
    open(LOG, "w", encoding="utf-8").close()
    log("resolving size ...")
    total = head_size()
    progress["total"] = total
    log("total size: {:.1f} MB".format(total / 1e6))

    log("preallocating {}".format(DEST))
    with open(DEST, "wb") as f:
        f.seek(total - 1)
        f.write(b"\0")

    ranges = []
    idx = 0
    start = 0
    while start < total:
        end = min(start + CHUNK - 1, total - 1)
        ranges.append((start, end, idx))
        idx += 1
        start = end + 1
    log("{} chunks, {} threads".format(len(ranges), THREADS))

    stop_event = threading.Event()
    mon = threading.Thread(target=monitor, args=(stop_event,), daemon=True)
    mon.start()

    t0 = time.time()
    from concurrent.futures import ThreadPoolExecutor, as_completed

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        futures = [pool.submit(fetch_range, s, e, i) for (s, e, i) in ranges]
        try:
            for fut in as_completed(futures):
                fut.result()
        finally:
            stop_event.set()

    elapsed = time.time() - t0
    log("download finished in {:.0f}s".format(elapsed))

    log("verifying sha256 ...")
    h = hashlib.sha256()
    with open(DEST, "rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            h.update(block)
    digest = h.hexdigest()
    if digest.lower() == EXPECTED_SHA256.lower():
        log("SHA256 OK: " + digest)
        log("FETCH_DONE_OK")
    else:
        log("SHA256 MISMATCH: got {} expected {}".format(digest, EXPECTED_SHA256))
        log("FETCH_DONE_BAD")


if __name__ == "__main__":
    main()
