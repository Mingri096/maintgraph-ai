"""故障诊断编排：候选召回、8.4 公式打分、Top-3 报告（11-5）与拒答策略。"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import time
import uuid
from typing import Any

from .. import db
from ..config import AGENT_VERSION, KNOWLEDGE_VERSION
from ..textutil import cosine, term_vector, tokenize
from . import llm
from .retrieval import get_index, knowledge_version
from .graph import neighbors

SAFETY_WEIGHT = {"low": 0.1, "medium": 0.5, "high": 1.0}
SAFETY_ORDER = {"low": 0, "medium": 1, "high": 2}
SUFFICIENT_SCORE = 0.32


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def _aliases(props: dict) -> list[str]:
    return [a for a in (props.get("aliases") or []) if a]


def _alias_hit(text: str, alias: str) -> bool:
    """别名匹配：子串命中，或别名 bigram 有一半以上出现在文本中（容忍「振动大」vs「振动明显增大」）。"""
    t = (text or "").lower()
    a = (alias or "").lower().strip()
    if not a:
        return False
    if a in t:
        return True
    atoks = set(tokenize(a))
    if len(atoks) < 2:
        return False
    ttoks = set(tokenize(t))
    return len(atoks & ttoks) / len(atoks) >= 0.5


def _matches(text: str, aliases: list[str]) -> bool:
    return any(_alias_hit(text, a) for a in aliases)


def _case_rows(equipment_id: str) -> list[dict[str, Any]]:
    return db.query("SELECT * FROM repair_case WHERE equipment_id=?", (equipment_id,))


_ABSENCE_RE = re.compile(r"(没有|无|未记录|缺失|不清楚|未知).{0,6}(报警|报警号|测量|数据|记录|参数)")


def _states_missing_data(inp: dict) -> bool:
    """用户主动说明缺少报警/测量数据，且没给出任何数值时，先追问而不是硬猜。"""
    text = inp.get("symptom_text") or ""
    if inp.get("alarm_code") or (inp.get("measurements") or {}):
        return False
    return bool(_ABSENCE_RE.search(text)) and not re.search(r"\d", text)


def _input_missing(inp: dict) -> list[str]:
    missing = []
    if not inp.get("alarm_code"):
        missing.append("缺少报警代码（alarm_code）")
    measurements = inp.get("measurements") or {}
    if not measurements:
        missing.append("缺少测量数据（振动/温度/电流等）")
    if not (inp.get("operating_hours") or inp.get("running_hours")):
        missing.append("缺少设备累计运行时长")
    if not inp.get("last_maintenance"):
        missing.append("缺少上次保养/维修记录")
    return missing


def _fault_mode_matches_case(fm: str, aliases: list[str], case: dict) -> bool:
    cause = (case.get("confirmed_cause") or "").lower()
    if not cause:
        return False
    return any(a.lower() in cause for a in [fm, *aliases]) or cause in fm.lower()


def run_diagnosis(equipment_id: str, inp: dict[str, Any]) -> dict[str, Any]:
    t0 = time.perf_counter()
    equipment = db.query_one("SELECT * FROM equipment WHERE id=? OR code=?", (equipment_id, equipment_id))
    if not equipment:
        raise KeyError(f"设备不存在：{equipment_id}")

    query_text = " ".join(filter(None, [
        inp.get("symptom_text") or inp.get("description") or "",
        inp.get("alarm_code") or "",
        " ".join(str(v) for v in (inp.get("measurements") or {}).values()),
        inp.get("operating_context") or "",
    ])).strip()
    if not query_text:
        raise ValueError("请提供故障现象描述（symptom_text）")

    index = get_index()
    retrieved = index.search(query_text, equipment["id"], top_k=50)
    retrieved_cases = index.search_cases(query_text, equipment["id"], top_k=10)
    qvec = term_vector(query_text)

    # 图谱邻居（hops<=3，用于候选召回与 graph_prox）
    hops = 3
    graph = neighbors(equipment["id"], hops=hops)
    hop_of = graph["nodes"]

    # 匹配到的症状实体 → INDICATES 候选
    symptom_hits: list[tuple[str, float]] = []
    for ent in db.query("SELECT * FROM entity WHERE type='Symptom'"):
        sim = cosine(qvec, term_vector(ent["name"] + " " + ent["props_json"]), index.idf)
        props = db.loads(ent.get("props_json"), {})
        if any(_alias_hit(query_text, a) for a in _aliases(props)) or _alias_hit(query_text, ent["name"]):
            sim = max(sim, 0.75)
        if sim >= 0.35:
            symptom_hits.append((ent["id"], max(sim, 0.4)))

    # 多个症状指向同一故障模式时用 noisy-OR 合成：1-(1-a)(1-b)，避免「只取最大值」丢失叠加证据；
    # 关系上若有 props.weight（本体里区分「强/弱指征」），先按权重缩放单条症状贡献。
    implied: dict[str, float] = {}
    for sym_id, sim in symptom_hits:
        for rel in db.query(
            "SELECT to_id, props_json FROM relation WHERE from_id=? AND type='INDICATES'", (sym_id,)
        ):
            weight = float((db.loads(rel.get("props_json"), {}) or {}).get("weight", 1.0) or 1.0)
            contrib = max(0.0, min(1.0, sim * weight))
            prev = implied.get(rel["to_id"], 0.0)
            implied[rel["to_id"]] = 1.0 - (1.0 - prev) * (1.0 - contrib)

    fault_modes = db.query("SELECT * FROM entity WHERE type='FaultMode'")
    ev_by_chunk = {
        r["chunk_id"]: r for r in db.query("SELECT * FROM evidence WHERE chunk_id IS NOT NULL")
    }

    candidates = []
    for fm in fault_modes:
        props = db.loads(fm["props_json"], {})
        aliases = _aliases(props) + [fm["name"]]
        fm_text = " ".join([fm["name"], props.get("description", ""), *aliases])
        sim_text = cosine(qvec, term_vector(fm_text), index.idf)
        if fm["id"] in implied:
            sim_text = max(sim_text, implied[fm["id"]])

        hop = hop_of.get(fm["id"])
        graph_prox = 1.0 / (1 + hop) if hop is not None else 0.0

        # 支持证据：检索命中且文本匹配故障模式，或实体自身挂载的证据
        support_chunks: list[str] = []
        entity_ev = db.loads(fm["evidence_ids_json"], [])
        for row in retrieved:
            if _matches(row["text"], aliases):
                support_chunks.append(row["chunk_id"])
        # 由实体证据 id 反查 chunk
        if entity_ev:
            marks = ",".join("?" for _ in entity_ev)
            for r in db.query(f"SELECT chunk_id FROM evidence WHERE id IN ({marks})", tuple(entity_ev)):
                if r["chunk_id"] and r["chunk_id"] not in support_chunks:
                    support_chunks.append(r["chunk_id"])

        supporting = []
        for cid in support_chunks[:4]:
            ev = ev_by_chunk.get(cid)
            if not ev:
                continue
            supporting.append({
                "evidence_id": ev["id"],
                "chunk_id": cid,
                "locator": ev["locator"],
                "snippet": ev["snippet"],
                "source_type": ev["source_type"],
                "confidence": ev["confidence"],
            })

        case_matches = [c for c in _case_rows(equipment["id"]) if _fault_mode_matches_case(fm["name"], aliases, c)]
        sim_case = 0.0
        case_evidence = []
        for c in case_matches:
            for cid in (db.loads(c["evidence_refs_json"], []) or []):
                if cid in index.by_id:
                    case_evidence.append(cid)
        case_scored = {r["case_id"]: r["score"] for r in retrieved_cases}
        if case_matches:
            sim_case = max([case_scored.get(c["id"], 0.0) for c in case_matches] + [0.5])
            sim_case = min(1.0, sim_case)

        evidence_strength = 0.0
        if supporting:
            avg_conf = sum(s["confidence"] for s in supporting) / len(supporting)
            evidence_strength = min(1.0, len(supporting) / 3.0) * avg_conf
            if case_evidence:
                evidence_strength = min(1.0, evidence_strength + 0.15)

        safety = props.get("safety_level", "medium")
        risk_penalty = SAFETY_WEIGHT.get(safety, 0.5)
        score = (
            0.30 * sim_text + 0.25 * sim_case + 0.20 * graph_prox
            + 0.25 * evidence_strength - 0.30 * risk_penalty
        )

        if score <= 0.05 and not supporting and graph_prox == 0:
            continue
        candidates.append({
            "fault_mode": fm["name"],
            "fault_mode_id": fm["id"],
            "score": round(score, 4),
            "parts": [
                r["name"] for r in db.query(
                    "SELECT e.name FROM relation rel JOIN entity e ON e.id=rel.to_id "
                    "WHERE rel.from_id=? AND rel.type='RESOLVED_BY'", (fm["id"],)
                )
            ],
            "safety_level": safety,
            "props": props,
            "supporting": supporting,
            "case_evidence": sorted(set(case_evidence))[:3],
            "components": {
                "sim_text": round(sim_text, 4),
                "sim_case": round(sim_case, 4),
                "graph_prox": round(graph_prox, 4),
                "evidence_strength": round(evidence_strength, 4),
                "risk_penalty": risk_penalty,
            },
        })

    candidates.sort(key=lambda c: c["score"], reverse=True)
    top = candidates[:3]

    # 反证：症状相似但结论不同的案例
    top_aliases = _aliases(top[0]["props"]) if top else []
    contradicting: list[str] = []
    for case in retrieved_cases:
        fc = case.get("confirmed_cause") or ""
        if not any(a.lower() in fc.lower() for a in top_aliases):
            if case["score"] >= 0.25:
                row = db.query_one("SELECT evidence_refs_json FROM repair_case WHERE id=?", (case["case_id"],))
                for cid in (db.loads(row["evidence_refs_json"], []) if row else []):
                    if cid in index.by_id:
                        contradicting.append(cid)
    contradicting = sorted(set(contradicting))[:3]

    missing = _input_missing(inp)
    if top and not top[0]["supporting"]:
        missing.append("知识库中缺少与该故障模式直接相关的文档证据")

    # 状态与拒答
    if not top:
        status = "insufficient"
        refusal = "现有知识库中没有找到与输入现象匹配的故障模式，建议补充设备资料或人工描述后再诊断。"
    elif _states_missing_data(inp):
        status = "insufficient"
        refusal = "输入中明确缺少报警号与测量数据，现有手册证据无法区分相近故障模式；请补充振动/温度测量值、报警代码与近期保养记录后再诊断。"
    elif top[0]["score"] < SUFFICIENT_SCORE or len(top[0]["supporting"]) < 2:
        status = "insufficient"
        refusal = "现有证据不足以给出可靠结论：请补充报警代码、振动/温度测量值、近期保养记录，或上传对应设备手册。"
    else:
        status = "sufficient"
        refusal = ""

    safety_level = "low"
    for c in top:
        if SAFETY_ORDER.get(c["safety_level"], 1) > SAFETY_ORDER.get(safety_level, 0):
            safety_level = c["safety_level"]

    next_checks: list[str] = []
    if top:
        next_checks.extend(top[0]["props"].get("required_checks") or [])
    next_checks.extend([m for m in missing if "缺少" in m])
    next_checks = list(dict.fromkeys(next_checks))[:6]

    # 可选：LLM 归纳（不改变数值与证据）
    llm_result = None
    if status == "sufficient":
        llm_result = llm.summarize(
            query_text,
            [{"evidence_id": s["evidence_id"], "snippet": s["snippet"]} for c in top for s in c["supporting"]],
            [{"fault_mode": c["fault_mode"], "score": c["score"]} for c in top],
        )

    limitations = [
        "本次运行基于合成设备与合成资料（synthetic），不代表真实设备结论。",
        "诊断仅依据知识库中已入库的文档与案例证据，未接入实时传感器。",
    ]
    if not llm.enabled():
        limitations.append("未配置 DEEPSEEK_API_KEY，当前为检索证据模式，未启用大模型归纳。")
    if llm.enabled() and llm_result is None:
        limitations.append("大模型调用失败，已回退到检索证据模式。")

    def reasoning_for(c: dict) -> str:
        base = (
            f"检索到 {len(c['supporting'])} 条文档证据、{len(c['case_evidence'])} 条案例证据；"
            f"文本相关度 {c['components']['sim_text']:.2f}，案例相关度 {c['components']['sim_case']:.2f}，"
            f"图谱接近度 {c['components']['graph_prox']:.2f}，证据强度 {c['components']['evidence_strength']:.2f}。"
        )
        if llm_result and c is top[0]:
            base += llm_result.get("reasoning_summary", "")
        return base

    report_candidates = []
    for rank, c in enumerate(top, start=1):
        report_candidates.append({
            "rank": rank,
            "fault_mode": c["fault_mode"],
            "reasoning_summary": reasoning_for(c),
            "supporting_evidence_ids": [s["evidence_id"] for s in c["supporting"]],
            "contradicting_evidence_ids": contradicting if rank == 1 else [],
            "missing_information": missing,
            "next_checks": next_checks,
            "safety_level": c["safety_level"],
            "score": c["score"],
            "scores_detail": c["components"],
            "supporting_evidence": c["supporting"],
            "case_evidence": c["case_evidence"],
            "fault_mode_id": c["fault_mode_id"],
            "parts": c["parts"],
        })

    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"
    report = {
        "run_id": run_id,
        "equipment": {
            "id": equipment["id"], "code": equipment["code"],
            "name": equipment["name"], "model": equipment.get("model"),
        },
        "input": inp,
        "status": status,
        "candidates": report_candidates,
        "limitations": limitations,
        "next_checks": next_checks,
        "safety_level": safety_level,
        "refusal_reason": refusal,
        "agent_version": AGENT_VERSION,
        "knowledge_version": knowledge_version(),
        "elapsed_ms": int((time.perf_counter() - t0) * 1000),
        "created_at": now(),
        "retrieval": {
            "top_evidence": [
                {
                    "evidence_id": ev_by_chunk[r["chunk_id"]]["id"] if r["chunk_id"] in ev_by_chunk else None,
                    "chunk_id": r["chunk_id"],
                    "locator": ev_by_chunk[r["chunk_id"]]["locator"] if r["chunk_id"] in ev_by_chunk else r["doc_title"],
                    "snippet": r["text"][:160],
                    "scores": r["scores"],
                }
                for r in retrieved[:8]
            ],
            "cases": retrieved_cases,
        },
    }

    db.insert("diagnosis_run", {
        "id": run_id, "equipment_id": equipment["id"],
        "input_json": db.dumps(inp), "status": status,
        "report_json": db.dumps(report), "agent_version": AGENT_VERSION,
        "knowledge_version": knowledge_version(), "created_at": now(),
    })
    for c in report_candidates:
        db.insert("diagnosis_candidate", {
            "id": f"{run_id}-R{c['rank']}", "run_id": run_id, "rank": c["rank"],
            "fault_mode": c["fault_mode"], "score": c["score"], "report_json": db.dumps(c),
        })
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": "agent", "action": "diagnosis_completed",
        "target_type": "diagnosis_run", "target_id": run_id,
        "payload_json": db.dumps({"status": status, "top": [c["fault_mode"] for c in report_candidates]}),
        "created_at": now(),
    })
    return report
