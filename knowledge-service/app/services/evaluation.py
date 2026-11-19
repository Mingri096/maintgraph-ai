"""评测：合成评测集上的检索召回、诊断命中与延迟（数字只写实跑结果）。"""
from __future__ import annotations

import datetime as dt
import json
import statistics
import time
import uuid
from typing import Any

from .. import db
from ..config import BASE_DIR
from .diagnosis import run_diagnosis
from .retrieval import get_index

DATASET = BASE_DIR / "evaluation" / "datasets" / "synthetic_queries.json"


def _load_dataset() -> list[dict[str, Any]]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def run_evaluation(dataset_name: str = "synthetic_queries") -> dict[str, Any]:
    items = _load_dataset()
    index = get_index()
    latencies: list[float] = []
    recall_hits = 0
    top1 = top3 = 0
    support_hits = 0
    refusal_total = refusal_ok = 0
    details = []

    for item in items:
        t0 = time.perf_counter()
        report = run_diagnosis(item["equipment_id"], {
            "symptom_text": item["query"],
            "alarm_code": item.get("alarm_code"),
            "measurements": item.get("measurements") or {},
        })
        latencies.append((time.perf_counter() - t0) * 1000)

        top_evidence = [e["snippet"] for e in report.get("retrieval", {}).get("top_evidence", [])]
        keywords = item.get("expected_evidence_keywords") or []
        hit = any(k in snippet for k in keywords for snippet in top_evidence)
        recall_hits += int(hit)

        names = [c["fault_mode"] for c in report["candidates"]]
        expected = item.get("expected_fault")
        if expected:
            if names and names[0] == expected:
                top1 += 1
            if expected in names[:3]:
                top3 += 1
        if report["candidates"] and report["candidates"][0]["supporting_evidence_ids"]:
            support_hits += 1
        if item.get("expect_refusal"):
            refusal_total += 1
            if report["status"] == "insufficient":
                refusal_ok += 1
        details.append({
            "id": item["id"], "query": item["query"], "status": report["status"],
            "top_candidates": names[:3], "evidence_hit": hit,
            "elapsed_ms": report.get("elapsed_ms"),
        })

    total = max(len(items), 1)
    metrics = {
        "dataset": dataset_name,
        "sample_count": len(items),
        "recall_at_5": round(recall_hits / total, 4),
        "top1_accuracy": round(top1 / total, 4),
        "top3_accuracy": round(top3 / total, 4),
        "evidence_support_rate": round(support_hits / total, 4),
        "refusal_accuracy": round(refusal_ok / refusal_total, 4) if refusal_total else None,
        "p50_ms": round(statistics.median(latencies), 1) if latencies else None,
        "p95_ms": round(sorted(latencies)[max(0, int(len(latencies) * 0.95) - 1)], 1) if latencies else None,
        "note": "指标仅在合成数据集上测量，不代表真实设备效果。",
        "details": details,
    }
    run_id = f"EVAL-{uuid.uuid4().hex[:10].upper()}"
    created_at = dt.datetime.now().isoformat(timespec="seconds")
    db.insert("evaluation_run", {
        "id": run_id, "dataset": dataset_name, "status": "completed",
        "metrics_json": db.dumps(metrics), "created_at": created_at,
    })
    out_dir = BASE_DIR / "evaluation" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"eval_{dt.datetime.now():%Y%m%d_%H%M%S}.json"
    out_file.write_text(json.dumps({"run_id": run_id, **metrics}, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"id": run_id, "dataset": dataset_name, "status": "completed",
            "created_at": created_at, "metrics": metrics}
