"""对运行中的 knowledge-service 执行一次 API 冒烟（HTTP 127.0.0.1:8000）。"""
from __future__ import annotations

import json
import sys
import urllib.request

BASE = "http://127.0.0.1:8000"
FAIL = []


def call(method: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"http_error": exc.code, "body": exc.read().decode("utf-8", "replace")}


def check(name: str, cond: bool, detail="") -> None:
    print(f"[{'OK' if cond else 'FAIL'}] {name} {detail}")
    if not cond:
        FAIL.append(name)


health = call("GET", "/api/v1/healthz")["data"]
check("healthz", health["status"] == "ok")

meta = call("GET", "/api/v1/meta")["data"]
check("meta counts", meta["counts"]["documents"] >= 6 and meta["counts"]["chunks"] >= 40, meta["counts"])

assets = call("GET", "/api/v1/assets")["data"]
check("assets list", len(assets) >= 6)
for a in assets:
    print("   ", a["id"], a["title"], a["parser"], a["status"], "review=", a["needs_review"])

detail = call("GET", "/api/v1/assets/DOC-540C5C3022")["data"]
check("asset detail", detail["chunk_count"] == 12 and detail["quality"].get("coverage") == 1.0,
      {"parser": detail["parser"], "types": detail["chunk_types"], "pages": detail["page_count"]})
first = detail["chunks"][0]
check("chunk locator", bool(first.get("locator")) and first.get("page_no") == 1,
      {"heading": first["heading"], "locator": first["locator"], "preview": first["preview"][:60]})

img_id = next(a["id"] for a in assets if a["parser"] == "pil-meta")
review = call("POST", f"/api/v1/assets/{img_id}/review", {"reviewer": "test", "approve": True, "note": "smoke"})["data"]
check("review", review["review_status"] == "approved" and review["needs_review"] is False)
after = call("GET", f"/api/v1/assets/{img_id}")["data"]
check("review persisted", after["needs_review"] is False and after["chunks"][0]["review_status"] == "approved")

job = call("POST", "/api/v1/assets/ingest", {
    "equipment_id": "EQ-CK6150",
    "paths": ["data/synthetic/docs/CK-6150_报警代码表.csv", "data/synthetic/docs/主轴温升趋势示意.png"],
})["data"]
check("ingest job", job["status"] == "completed" and len(job["documents"]) == 2 and not job["errors"], job["job_id"])
job_detail = call("GET", f"/api/v1/ingest/jobs/{job['job_id']}")["data"]
check("ingest job detail", job_detail["status"] == "completed" and job_detail["processed"] == 2)

rebuild = call("POST", "/api/v1/assets/rebuild-index")["data"]
check("rebuild index", rebuild["status"] == "rebuilt" and rebuild["chunks"] >= 42, rebuild)

search = call("POST", "/api/v1/search", {"query": "主轴温升偏快 润滑脂 LG-2", "equipment_id": "EQ-CK6150", "top_k": 3})["data"]
check("search", len(search["results"]) >= 1 and search["results"][0]["evidence_id"], search["results"][0]["heading"])

print("\nFAILED:", FAIL if FAIL else "none")
if __name__ == "__main__":
    sys.exit(1 if FAIL else 0)
