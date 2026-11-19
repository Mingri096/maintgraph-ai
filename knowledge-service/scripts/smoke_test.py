"""端到端最小闭环冒烟测试（HTTP 层）。

用法：
    python scripts/smoke_test.py [--base http://127.0.0.1:8000]

流程：设备档案 → 检索 → 诊断 → 诊断报告 → 工单草稿 → 工单审批
     → 维修反馈 → 知识变更审批 → 评测。结果写入 scripts/smoke_result.json。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:8000"
OUT = pathlib.Path(__file__).with_name("smoke_result.json")


def call(method: str, path: str, payload: dict | None = None) -> dict:
    url = BASE + path
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        raise RuntimeError(f"{method} {path} -> HTTP {exc.code}: {detail}") from None
    if body.get("code") != 0:
        raise RuntimeError(f"{method} {path} -> {body.get('code')} {body.get('message')}")
    return body


def main() -> None:
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default=BASE)
    args = parser.parse_args()
    BASE = args.base.rstrip("/")

    out: dict = {}

    meta = call("GET", "/api/v1/meta")["data"]
    out["meta"] = meta
    print("[1/9] meta ok, knowledge_version =", meta["knowledge_version"], "counts =", meta["counts"])

    eqs = call("GET", "/api/v1/equipment")["data"]
    assert eqs, "no equipment seeded"
    eq = eqs[0]
    eq_id = eq["id"]
    out["equipment"] = eq
    print("[2/9] equipment:", eq["id"], eq["name"])

    search = call("POST", "/api/v1/search", {"query": "主轴异响 振动", "equipment_id": eq_id, "top_k": 5})["data"]
    assert search["results"], "search returned nothing"
    out["search"] = search
    print("[3/9] search hits:", len(search["results"]), "top:", search["results"][0].get("doc_title"),
          "|", search["results"][0].get("locator"))

    run = call("POST", "/api/v1/diagnosis/runs", {
        "equipment_id": eq_id,
        "symptom_text": "加工时主轴异响，转速 1500 r/min 以上振动明显增大",
        "operating_context": "连续加工 3 小时后出现",
        "operating_hours": "设备累计运行约 12000 小时",
        "measurements": {"spindle_vibration_mm_s": 4.8},
    })["data"]
    out["diagnosis"] = run
    run_id = run["run_id"]
    print("[4/9] diagnosis:", run_id, "status:", run["status"], "candidates:", len(run["candidates"]))
    for c in run["candidates"]:
        print("      #%s %s score=%.2f safety=%s" % (c["rank"], c["fault_mode"], c["score"], c["safety_level"]))

    detail = call("GET", f"/api/v1/diagnosis/runs/{run_id}")["data"]
    out["diagnosis_detail"] = detail
    print("[5/9] report detail ok, evidence ids:", len(detail["candidates"][0]["supporting_evidence_ids"]))

    draft = call("POST", "/api/v1/work-orders/drafts", {"run_id": run_id, "rank": 1})["data"]
    out["work_order"] = draft
    wo_id = draft["id"]
    print("[6/9] work order draft:", wo_id, draft["code"], "status:", draft["status"])

    approved = call("POST", f"/api/v1/work-orders/{wo_id}/approve", {"approver": "maintenance.lead"})["data"]
    out["work_order_approved"] = approved
    print("[7/9] work order approved ->", approved["status"])

    fb = call("POST", "/api/v1/repair-feedback", {
        "work_order_id": wo_id,
        "submitter": "operator.li",
        "confirmed_cause": "主轴前轴承磨损导致振动",
        "action_taken": "更换主轴前轴承并重新预紧",
        "parts_used": ["轴承 7014C"],
        "outcome": "修复后振动恢复正常",
        "duration_minutes": 120,
        "evidence_refs": detail["candidates"][0]["supporting_evidence_ids"][:2],
    })["data"]
    out["feedback"] = fb
    print("[8/9] feedback submitted:", fb["feedback_id"], "knowledge_change:", fb.get("knowledge_change_id"))

    changes = call("GET", "/api/v1/knowledge-changes")["data"]
    out["knowledge_changes"] = changes
    if changes:
        ch = changes[0]
        reviewed = call("POST", f"/api/v1/knowledge-changes/{ch['id']}/approve",
                        {"reviewer": "knowledge.curator", "approve": True, "comment": "冒烟测试审核通过"})["data"]
        out["knowledge_change_reviewed"] = reviewed
        print("      knowledge change:", ch["id"], "->", reviewed.get("status"))

    ev = call("POST", "/api/v1/evaluation/runs", {})["data"]
    out["evaluation"] = ev
    print("[9/9] evaluation:", ev.get("id"), "metrics:", json.dumps(ev.get("metrics", {}), ensure_ascii=False))

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("done ->", OUT)


if __name__ == "__main__":
    main()
