"""工单草稿、人工审批、维修反馈与知识变更（7.8 闭环）。"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from .. import db
from .retrieval import ensure_index, knowledge_version

PENDING, APPROVED, REJECTED, PUBLISHED = "pending", "approved", "rejected", "published"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _run(run_id: str) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM diagnosis_run WHERE id=?", (run_id,))
    if not row:
        raise KeyError(f"诊断记录不存在：{run_id}")
    row["report"] = db.loads(row.pop("report_json"), {})
    row["input"] = db.loads(row.pop("input_json"), {})
    return row


def create_work_order_draft(run_id: str, rank: int = 1, created_by: str = "agent") -> dict[str, Any]:
    run = _run(run_id)
    report = run["report"]
    candidates = report.get("candidates") or []
    if not candidates:
        raise ValueError("该诊断没有候选故障，无法生成工单草稿")
    cand = next((c for c in candidates if c["rank"] == rank), candidates[0])
    order_id = f"WO-{uuid.uuid4().hex[:10].upper()}"
    eq_name = (report.get("equipment") or {}).get("name") or run.get("equipment_id") or "未知设备"
    title = f"{eq_name}：{cand['fault_mode']} 排查与处置"
    steps = cand.get("next_checks") or []
    description = "\n".join([
        f"诊断运行：{run_id}（状态 {report.get('status')}）",
        f"候选故障：{cand['fault_mode']}（rank {cand['rank']}，score {cand['score']}）",
        "建议检查项：",
        *[f"- {s}" for s in steps],
        "支持证据：",
        *[f"- {e}" for e in cand.get("supporting_evidence_ids", [])],
        "本工单为 AI 辅助草稿，必须由维修人员确认后执行。",
    ])
    db.insert("work_order", {
        "id": order_id, "code": f"WO-{dt.datetime.now():%Y%m%d}-{order_id[-4:]}",
        "equipment_id": run["equipment_id"], "run_id": run_id, "candidate_rank": cand["rank"],
        "title": title, "description": description,
        "parts_json": db.dumps(cand.get("parts") or []),
        "tools_json": db.dumps([]), "safety": cand.get("safety_level", "medium"),
        "status": "draft", "created_by": created_by, "created_at": now(),
    })
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": created_by, "action": "work_order_drafted",
        "target_type": "work_order", "target_id": order_id,
        "payload_json": db.dumps({"run_id": run_id, "rank": cand["rank"]}), "created_at": now(),
    })
    return get_work_order(order_id)


def get_work_order(order_id: str) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM work_order WHERE id=? OR code=?", (order_id, order_id))
    if not row:
        raise KeyError(f"工单不存在：{order_id}")
    row["parts"] = db.loads(row.pop("parts_json"), [])
    row["tools"] = db.loads(row.pop("tools_json"), [])
    return row


def list_work_orders() -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM work_order ORDER BY created_at DESC")
    for r in rows:
        r["parts"] = db.loads(r.pop("parts_json"), [])
        r["tools"] = db.loads(r.pop("tools_json"), [])
    return rows


def approve_work_order(order_id: str, approver: str) -> dict[str, Any]:
    order = get_work_order(order_id)
    if order["status"] != "draft":
        raise ValueError(f"工单当前状态为 {order['status']}，不能审批")
    db.execute(
        "UPDATE work_order SET status='approved', approved_by=? WHERE id=?",
        (approver, order["id"]),
    )
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": approver, "action": "work_order_approved",
        "target_type": "work_order", "target_id": order["id"], "payload_json": "{}",
        "created_at": now(),
    })
    return get_work_order(order["id"])


def submit_feedback(
    work_order_id: str, submitter: str, confirmed_cause: str | None = None,
    action_taken: str | None = None, parts_used: list[str] | None = None,
    outcome: str | None = None, duration_minutes: int | None = None,
    symptom_original: str | None = None, evidence_refs: list[str] | None = None,
) -> dict[str, Any]:
    order = get_work_order(work_order_id)
    if order["status"] not in ("approved", "in_progress", "closed"):
        raise ValueError("工单尚未审批，不能提交维修反馈")
    fb_id = f"FB-{uuid.uuid4().hex[:10].upper()}"
    db.insert("repair_feedback", {
        "id": fb_id, "work_order_id": order["id"], "submitter": submitter,
        "symptom_original": symptom_original or order["title"],
        "confirmed_cause": confirmed_cause, "action_taken": action_taken,
        "parts_used_json": db.dumps(parts_used or []), "outcome": outcome,
        "duration_minutes": duration_minutes,
        "evidence_refs_json": db.dumps(evidence_refs or []), "created_at": now(),
    })
    # 自动生成待审知识变更（不直接改正式区）
    change_id = f"KC-{uuid.uuid4().hex[:10].upper()}"
    db.insert("knowledge_change", {
        "id": change_id, "change_type": "repair_case", "target_type": "repair_case",
        "target_id": fb_id,
        "payload_json": db.dumps({
            "feedback_id": fb_id,
            "equipment_id": order["equipment_id"],
            "work_order_id": order["id"],
            "symptom": symptom_original or order["title"],
            "confirmed_cause": confirmed_cause,
            "action_taken": action_taken,
            "parts_used": parts_used or [],
            "outcome": outcome,
            "duration_minutes": duration_minutes,
            "evidence_ids": evidence_refs or [],
        }),
        "source_feedback_id": fb_id, "status": PENDING, "reviewer": None,
        "comment": None, "rollback_point": knowledge_version(),
        "created_at": now(), "published_at": None,
    })
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": submitter, "action": "feedback_submitted",
        "target_type": "repair_feedback", "target_id": fb_id,
        "payload_json": db.dumps({"work_order": order["id"], "knowledge_change": change_id}),
        "created_at": now(),
    })
    return {"feedback_id": fb_id, "knowledge_change_id": change_id}


def get_knowledge_change(change_id: str) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM knowledge_change WHERE id=?", (change_id,))
    if not row:
        raise KeyError(f"知识变更不存在：{change_id}")
    row["payload"] = db.loads(row.pop("payload_json"), {})
    return row


def list_knowledge_changes() -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM knowledge_change ORDER BY created_at DESC")
    for r in rows:
        r["payload"] = db.loads(r.pop("payload_json"), {})
    return rows


def propose_knowledge_change(
    title: str, summary: str = "", equipment_id: str | None = None,
    evidence_ids: list[str] | None = None, proposer: str = "agent",
) -> dict[str, Any]:
    """Agent/人提交一条待审知识提案，不直接改正式区。"""
    if not (title or "").strip():
        raise ValueError("知识更新标题不能为空")
    change_id = f"KC-{uuid.uuid4().hex[:10].upper()}"
    db.insert("knowledge_change", {
        "id": change_id, "change_type": "proposal", "target_type": "knowledge",
        "target_id": change_id,
        "payload_json": db.dumps({
            "title": title.strip(), "summary": summary, "equipment_id": equipment_id,
            "evidence_ids": evidence_ids or [], "proposer": proposer,
        }),
        "source_feedback_id": None, "status": PENDING, "reviewer": None,
        "comment": None, "rollback_point": knowledge_version(),
        "created_at": now(), "published_at": None,
    })
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": proposer, "action": "knowledge_change_proposed",
        "target_type": "knowledge_change", "target_id": change_id,
        "payload_json": db.dumps({"title": title.strip(), "equipment_id": equipment_id}),
        "created_at": now(),
    })
    return get_knowledge_change(change_id)


def approve_knowledge_change(change_id: str, reviewer: str, approve: bool, comment: str = "") -> dict[str, Any]:
    change = get_knowledge_change(change_id)
    if change["status"] != PENDING:
        raise ValueError(f"变更当前状态为 {change['status']}，不能重复审批")
    if not approve:
        db.execute(
            "UPDATE knowledge_change SET status=?, reviewer=?, comment=? WHERE id=?",
            (REJECTED, reviewer, comment, change_id),
        )
        db.insert("audit_log", {
            "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": reviewer, "action": "knowledge_change_rejected",
            "target_type": "knowledge_change", "target_id": change_id,
            "payload_json": db.dumps({"comment": comment}), "created_at": now(),
        })
        return get_knowledge_change(change_id)

    if change["change_type"] == "proposal":
        payload = change["payload"]
        old_version = change["rollback_point"] or knowledge_version()
        new_version = bump_knowledge_version(old_version, f"采纳知识提案：{payload.get('title', '')[:40]}")
        db.execute(
            "UPDATE knowledge_change SET status=?, reviewer=?, comment=?, published_at=? WHERE id=?",
            (PUBLISHED, reviewer, comment, now(), change_id),
        )
        db.insert("audit_log", {
            "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": reviewer, "action": "knowledge_change_published",
            "target_type": "knowledge_change", "target_id": change_id,
            "payload_json": db.dumps({"proposal": change_id, "version": new_version}),
            "created_at": now(),
        })
        ensure_index()
        return {
            "change": get_knowledge_change(change_id),
            "status": PUBLISHED,
            "knowledge_version": new_version,
            "title": payload.get("title"),
        }

    payload = change["payload"]
    case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"
    case_no = f"CK-SYN-{uuid.uuid4().hex[:4].upper()}"
    case_row = {
        "id": case_id, "equipment_id": payload.get("equipment_id"),
        "case_no": case_no, "occurred_at": now(),
        "symptom_original": payload.get("symptom") or "",
        "alarm_code": None, "operating_context": "现场维修反馈",
        "measurements_json": "{}", "inspection_steps_json": "[]",
        "confirmed_cause": payload.get("confirmed_cause"),
        "action_taken": payload.get("action_taken"),
        "parts_used_json": db.dumps(payload.get("parts_used") or []),
        "outcome": payload.get("outcome"), "duration_minutes": payload.get("duration_minutes"),
        "evidence_refs_json": db.dumps(payload.get("evidence_refs") or []),
        "reviewer_status": "approved", "synthetic": 1, "created_at": now(),
    }
    db.insert("repair_case", case_row)
    db.insert("evidence", {
        "id": f"EV-{case_id}", "source_type": "case", "source_id": case_id,
        "document_id": None, "chunk_id": None, "case_id": case_id,
        "locator": f"维修案例 {case_no}（来自反馈 {payload.get('feedback_id')}）",
        "snippet": f"{case_row['symptom_original']} → {case_row['confirmed_cause'] or '原因待确认'}；处置：{case_row['action_taken'] or '—'}",
        "confidence": 0.7, "created_at": now(),
    })

    old_version = change["rollback_point"] or knowledge_version()
    new_version = bump_knowledge_version(old_version, f"发布维修反馈 {payload.get('feedback_id')} 为案例 {case_no}")
    db.execute(
        "UPDATE knowledge_change SET status=?, reviewer=?, comment=?, published_at=? WHERE id=?",
        (PUBLISHED, reviewer, comment, now(), change_id),
    )
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": reviewer, "action": "knowledge_change_published",
        "target_type": "knowledge_change", "target_id": change_id,
        "payload_json": db.dumps({"case": case_no, "version": new_version}),
        "created_at": now(),
    })
    ensure_index()
    return {
        "change": get_knowledge_change(change_id),
        "status": PUBLISHED,
        "case_no": case_no,
        "knowledge_version": new_version,
    }


def bump_knowledge_version(prev: str, changelog: str) -> str:
    parts = prev.replace("kv-", "").split(".")
    try:
        patch = int(parts[-1]) + 1
    except Exception:
        patch = 1
    new_version = "kv-" + ".".join(parts[:-1] + [str(patch)]) if len(parts) > 1 else f"kv-0.1.{patch}"
    db.insert("knowledge_version", {
        "id": f"KVV-{uuid.uuid4().hex[:8]}", "version": new_version,
        "changelog": changelog, "created_at": now(),
    })
    return new_version
