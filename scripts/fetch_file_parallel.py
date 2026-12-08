"""通用多线程分段下载（断点续传，GitHub 直连/镜像轮换）。

用法：
  .venv/Scripts/python.exe scripts/fetch_file_parallel.py <url> <dest> [expected_size]

状态文件：<dest>.state.json（记录已完成分块），中断后重跑只补缺失分块。
"""
import json
import os
import sys
import threading
import time
import urllib.request

THREADS = 16
CHUNK = 4 * 1024 * 1024
MIRRORS = ["https://ghfast.top/", "https://ghproxy.net/"]

url = sys.argv[1]
dest = os.path.abspath(sys.argv[2])
expected = int(sys.argv[3]) if len(sys.argv) > 3 else None
state_path = dest + ".state.json"
os.makedirs(os.path.dirname(dest), exist_ok=True)

_lock = threading.Lock()
progress = {"done": 0, "total": expected or 0, "start": time.time()}


def log(msg):
    line = "{} {}\n".format(time.strftime("%H:%M:%S"), msg)
    with _lock:
        with open(dest + ".download.log", "a", encoding="utf-8") as f:
            f.write(line)


def head_size(u):
    for cand in [u] + [m + u for m in MIRRORS]:
        try:
            req = urllib.request.Request(cand, method="HEAD")
            with urllib.request.urlopen(req, timeout=30) as r:
                n = int(r.headers.get("Content-Length") or 0)
                if n:
                    return n
        except Exception as e:
            log("HEAD failed %s: %s" % (cand[:80], e))
    return 0


total = expected or head_size(url)
if not total:
    sys.exit("cannot determine size")
progress["total"] = total

state = {"url": url, "size": total, "chunks": []}
if os.path.exists(state_path):
    try:
        with open(state_path, "r", encoding="utf-8") as f:
            old = json.load(f)
        if old.get("size") == total and old.get("url") == url:
            state = old
    except Exception:
        pass
done_chunks = set(state.get("chunks", []))

if not os.path.exists(dest):
    with open(dest, "wb") as f:
        f.truncate(total)

nchunks = (total + CHUNK - 1) // CHUNK
todo = [i for i in range(nchunks) if i not in done_chunks]
log("total=%d chunks=%d todo=%d" % (total, nchunks, len(todo)))
progress["done"] = len(done_chunks) * CHUNK


def save_state():
    with _lock:
        tmp = state_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"url": url, "size": total, "chunks": sorted(done_chunks)}, f)
        os.replace(tmp, state_path)


def fetch_chunk(i):
    start = i * CHUNK
    end = min(start + CHUNK, total) - 1
    size = end - start + 1
    cands = [url] + [m + url for m in MIRRORS]
    for attempt in range(1000):
        cand = cands[attempt % len(cands)]
        try:
            req = urllib.request.Request(cand, headers={"Range": "bytes=%d-%d" % (start, end)})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            if len(data) != size:
                raise IOError("short read %d != %d" % (len(data), size))
            with _lock:
                with open(dest, "r+b") as f:
                    f.seek(start)
                    f.write(data)
            with _lock:
                done_chunks.add(i)
                progress["done"] += size
            if int(time.time() * 10) % 20 == 0:
                save_state()
                log("chunk %d done, %.1f%%" % (i, 100.0 * progress["done"] / total))
            return
        except Exception as e:
            if attempt % 5 == 0:
                log("chunk %d retry %d: %s" % (i, attempt, str(e)[:100]))
            time.sleep(min(5, 1 + attempt))


threads = []
for i in todo:
    t = threading.Thread(target=fetch_chunk, args=(i,), daemon=True)
    t.start()
    threads.append(t)
    while sum(1 for x in threads if x.is_alive()) >= THREADS:
        time.sleep(0.05)
for t in threads:
    t.join()
save_state()
log("ALL DONE %.1f%%" % (100.0 * progress["done"] / total))
print("downloaded %s (%d bytes)" % (dest, total))
