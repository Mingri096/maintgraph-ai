"""首次启动时写入合成设备、合成手册、合成案例与本体种子数据（幂等）。"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from . import db
from .config import BASE_DIR, KNOWLEDGE_VERSION
from .services.ingest import ingest_file, now
from .services.retrieval import ensure_index

SYNTH = BASE_DIR / "data" / "synthetic"


def _chunk_texts() -> list[dict]:
    return db.query("SELECT id, text FROM document_chunk")


def resolve_chunks(keywords: list[str], limit: int = 3) -> list[str]:
    chunks = _chunk_texts()
    out: list[str] = []
    for kw in keywords or []:
        for c in chunks:
            if kw in c["text"] and c["id"] not in out:
                out.append(c["id"])
                break
        if len(out) >= limit:
            break
    if not out and chunks:
        out = [chunks[0]["id"]]
    return out[:limit]


def ensure_seed() -> None:
    db.init_db()
    if db.query_one("SELECT COUNT(*) c FROM equipment")["c"] > 0:
        return

    db.insert("sys_user", {
        "id": "USR-ADMIN", "name": "管理员", "role": "admin", "created_at": now(),
    })
    eq_id = "EQ-CK6150"
    db.insert("equipment", {
        "id": eq_id, "code": "CK-6150", "name": "数控车床 CK-6150（合成）",
        "model": "CK-6150", "manufacturer": "合成设备（synthetic）",
        "location": "合成车间 A 区", "status": "active",
        "props_json": db.dumps({"synthetic": True, "note": "演示用合成设备，非真实设备"}),
        "created_at": now(),
    })

    # 1) 合成手册入库
    manual = SYNTH / "manual_ck6150.txt"
    result = ingest_file(eq_id, manual, title="CK-6150 合成操作与维护手册", doc_type="manual")
    if not result.get("document_id"):
        raise RuntimeError("合成手册入库失败")

    # 2) 合成维修案例
    cases = json.loads((SYNTH / "repair_cases.json").read_text(encoding="utf-8"))["cases"]
    for idx, case in enumerate(cases):
        case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"
        refs = resolve_chunks(case.get("evidence_keywords") or [])
        db.insert("repair_case", {
            "id": case_id, "equipment_id": eq_id, "case_no": case["case_no"],
            "occurred_at": case.get("occurred_at"), "symptom_original": case["symptom_original"],
            "alarm_code": case.get("alarm_code"), "operating_context": case.get("operating_context"),
            "measurements_json": db.dumps(case.get("measurements") or {}),
            "inspection_steps_json": db.dumps(case.get("inspection_steps") or []),
            "confirmed_cause": case.get("confirmed_cause"), "action_taken": case.get("action_taken"),
            "parts_used_json": db.dumps(case.get("parts_used") or []),
            "outcome": case.get("outcome"), "duration_minutes": case.get("duration_minutes"),
            "evidence_refs_json": db.dumps(refs), "reviewer_status": "approved",
            "synthetic": 1, "created_at": now(),
        })
        db.insert("evidence", {
            "id": f"EV-{case_id}", "source_type": "case", "source_id": case_id,
            "document_id": None, "chunk_id": None, "case_id": case_id,
            "locator": f"合成维修案例 {case['case_no']}",
            "snippet": f"{case['symptom_original']} → {case.get('confirmed_cause') or '原因待确认'}",
            "confidence": 0.7, "created_at": now(),
        })

    # 3) 本体种子（实体先、关系后）
    onto = json.loads((SYNTH / "ontology_seed.json").read_text(encoding="utf-8"))
    for ent in onto["entities"]:
        evidence_ids = [f"EV-{chunk_id}" for chunk_id in resolve_chunks(ent.get("evidence_keywords") or [])]
        db.insert("entity", {
            "id": ent["id"], "type": ent["type"], "name": ent["name"],
            "props_json": db.dumps(ent.get("props") or {}),
            "evidence_ids_json": db.dumps(evidence_ids),
            "version": KNOWLEDGE_VERSION, "created_at": now(),
        })
    for rel in onto["relations"]:
        rel_id = f"REL-{rel['from']}-{rel['type']}-{rel['to']}"
        evidence_ids = [f"EV-{chunk_id}" for chunk_id in resolve_chunks(rel.get("evidence_keywords") or [])]
        db.insert("relation", {
            "id": rel_id, "type": rel["type"], "from_id": rel["from"], "to_id": rel["to"],
            "props_json": db.dumps(rel.get("props") or {}),
            "evidence_ids_json": db.dumps(evidence_ids),
            "version": KNOWLEDGE_VERSION, "created_at": now(),
        })

    db.insert("knowledge_version", {
        "id": "KVV-0001", "version": KNOWLEDGE_VERSION,
        "changelog": "初始知识版本：合成手册 + 5 条合成案例 + 本体 v0.1",
        "created_at": now(),
    })
    ensure_index()
