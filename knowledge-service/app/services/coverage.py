"""知识库覆盖度与缺口审计（只读，供 Agent/管理端调用）。

统计维度：设备、文档类型、分块定位、图谱、维修案例、审阅/质量；
输出 P0/P1/P2 缺口与抽样，供「知识库还缺什么」类问题作答。
"""
from __future__ import annotations

import datetime as dt
import json
from typing import Any

from .. import db

# 期望覆盖的文档类别（用于缺口判断）
EXPECTED_DOC_CATEGORIES = {
    "operation_manual": "操作/维护手册",
    "alarm_table": "报警代码表",
    "parts_catalog": "备件目录",
    "maintenance_plan": "保养/点检计划",
    "inspection_standard": "验收/检修标准",
    "real_case": "真实维修案例",
}


def _rows(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    return db.query(sql, params)


def build_coverage(equipment_id: str | None = None) -> dict[str, Any]:
    """返回覆盖度统计 + P0/P1/P2 缺口 + 抽样。"""
    eq_sql = "SELECT id, code, name, model FROM equipment"
    docs_sql = "SELECT * FROM asset_document"
    chunks_sql = "SELECT * FROM document_chunk"
    if equipment_id:
        docs_sql += " WHERE equipment_id=?"
        rows = _rows("SELECT id FROM asset_document WHERE equipment_id=?", (equipment_id,))
        doc_ids = [r["id"] for r in rows]
        chunks_sql = "SELECT * FROM document_chunk" + (
            " WHERE document_id IN (%s)" % ",".join("?" * len(doc_ids)) if doc_ids else " WHERE 0"
        )
    else:
        doc_ids = None
    equipment = _rows(eq_sql)
    docs = _rows(docs_sql, (equipment_id,) if equipment_id else ())
    chunks = _rows(chunks_sql, tuple(doc_ids) if doc_ids else ())
    cases = _rows("SELECT * FROM repair_case")
    entities = _rows("SELECT * FROM entity")
    relations = _rows("SELECT * FROM relation")
    changes = _rows("SELECT * FROM knowledge_change")
    evaluations = _rows("SELECT * FROM evaluation_run")

    total_chars = sum(len(c.get("text") or "") for c in chunks)
    doc_types: dict[str, int] = {}
    for d in docs:
        doc_types[d.get("doc_type") or "unknown"] = doc_types.get(d.get("doc_type") or "unknown", 0) + 1
    chunk_types: dict[str, int] = {}
    for c in chunks:
        chunk_types[c.get("chunk_type") or "unknown"] = chunk_types.get(c.get("chunk_type") or "unknown", 0) + 1

    # 分块定位完整度
    missing_page = 0
    missing_locator = 0
    for c in chunks:
        loc = {}
        try:
            loc = json.loads(c.get("locator_json") or "{}")
        except Exception:
            loc = {}
        if c.get("page_no") is None and not loc.get("locator") and not loc.get("row") and not loc.get("sheet"):
            missing_page += 1
        if not (loc.get("heading") or loc.get("locator") or loc.get("page") or loc.get("row")):
            missing_locator += 1

    # 图谱覆盖
    linked_ids: set[str] = set()
    for r in relations:
        linked_ids.add(r.get("from_id"))
        linked_ids.add(r.get("to_id"))
    isolated = [e for e in entities if e.get("id") not in linked_ids]

    # 案例覆盖
    synthetic = sum(1 for c in cases if c.get("synthetic"))
    real = len(cases) - synthetic
    approved_cases = sum(1 for c in cases if (c.get("reviewer_status") or "") == "approved")

    # 文档类别覆盖
    titles = " ".join((d.get("title") or "") for d in docs)
    types = set(doc_types)
    has_plan = any(k in titles for k in ("保养", "点检", "计划", "润滑表", "周期表"))
    has_standard = any(k in titles for k in ("验收", "质检", "标准", "检验"))
    has_manual = "txt" in types or "docx" in types or "pdf" in types
    has_alarm = any("报警" in (d.get("title") or "") for d in docs)
    has_parts = any("备件" in (d.get("title") or "") for d in docs)

    gaps: list[dict[str, Any]] = []
    if real == 0:
        gaps.append({
            "priority": "P0", "title": f"无真实维修案例（{len(cases)} 条全部为 synthetic 标注）",
            "detail": "repair_case 表案例均为合成示例，缺少真实工单/反馈沉淀。",
            "action": "上线后通过维修反馈（submit_repair_feedback→KC 待审）逐步积累真实案例。",
        })
    if not has_plan:
        gaps.append({
            "priority": "P0", "title": "缺少保养/点检计划类文档",
            "detail": "已有手册含润滑保养章节，但没有独立的保养计划、点检表或周期维护清单。",
            "action": "导入《CK-6150 点检表/保养计划》并抽检周期与责任人字段。",
        })
    if not has_standard:
        gaps.append({
            "priority": "P0", "title": "缺少验收/检修标准",
            "detail": "工单验收标准目前只能引用手册泛化描述，缺少量化判定标准。",
            "action": "补充《主轴检修验收标准》（振动/温升/同轴度阈值）。",
        })
    if "image" in types:
        img_docs = [d for d in docs if d.get("doc_type") == "image"]
        img_chunks = [c for c in chunks if any(d.get("id") == c.get("document_id") for d in img_docs)]
        img_chars = sum(len(c.get("text") or "") for c in img_chunks)
        if img_chars < 200:
            gaps.append({
                "priority": "P1", "title": f"图片类资产（{len(img_docs)} 份）仅有元信息、无 OCR 文本",
                "detail": f"图片文档分块仅 {img_chars} 字符，未做 OCR/结构化，趋势图无法被检索。",
                "action": "对图片资产启用 OCR 或人工补录趋势数据表。",
            })
    if missing_page:
        gaps.append({
            "priority": "P1", "title": f"{missing_page} 个分块缺少页码/行号定位",
            "detail": "xlsx/csv 类表格按工作表行定位，其余分块有页码；仍存在定位为空的分块。",
            "action": "解析时补齐 locator_json（page/row/sheet）。",
        })
    dup_titles = {}
    for d in docs:
        dup_titles.setdefault(d.get("title") or "", []).append(d.get("id"))
    dups = {t: ids for t, ids in dup_titles.items() if len(ids) > 1}
    if dups:
        gaps.append({
            "priority": "P1", "title": f"{len(dups)} 组同名文档存在重复版本",
            "detail": "；".join(f"{t}（{','.join(i[:12] for i in ids)}）" for t, ids in dups.items()) + "，存在版本歧义。",
            "action": "确认主版本并标记其余为 stale，或在版本字段中区分来源。",
        })
    if isolated:
        gaps.append({
            "priority": "P2", "title": f"图谱有 {len(isolated)} 个孤立实体",
            "detail": "实体未参与任何关系，图谱推理无法触达。",
            "action": "补实体关系或在建图规则中增加兜底关联。",
        })
    if not changes:
        gaps.append({
            "priority": "P2", "title": "暂无待审知识变更记录",
            "detail": "knowledge_change 表为空，反馈闭环尚未产生数据。",
            "action": "完成一次维修反馈提交，产生 KC-pending 记录。",
        })
    if not evaluations:
        gaps.append({
            "priority": "P2", "title": "尚未运行知识质量抽检",
            "detail": "evaluation_run 表为空，缺少检索命中率/答案质量指标。",
            "action": "执行 evaluation 脚本并登记结果。",
        })

    # 抽样
    chunk_samples = [
        {"chunk_id": c.get("id"), "document_id": c.get("document_id"),
         "page": c.get("page_no"), "heading": c.get("heading"),
         "locator": c.get("locator_json")}
        for c in chunks[:3]
    ]
    doc_samples = [
        {"document_id": d.get("id"), "title": d.get("title"), "doc_type": d.get("doc_type"),
         "status": d.get("status"), "needs_review": d.get("needs_review"), "stale": d.get("stale")}
        for d in docs[:6]
    ]

    return {
        "equipment": equipment,
        "documents": {
            "total": len(docs), "by_type": doc_types, "by_status":
                {s: sum(1 for d in docs if d.get("status") == s) for s in set(d.get("status") for d in docs)},
            "needs_review": sum(1 for d in docs if d.get("needs_review")),
            "stale": sum(1 for d in docs if d.get("stale")),
        },
        "chunks": {
            "total": len(chunks), "by_type": chunk_types, "total_chars": total_chars,
            "missing_page_or_row": missing_page, "missing_locator": missing_locator,
        },
        "graph": {
            "entities": len(entities), "relations": len(relations),
            "entity_types": {t: sum(1 for e in entities if e.get("type") == t)
                             for t in sorted(set(e.get("type") for e in entities))},
            "relation_types": {t: sum(1 for r in relations if r.get("type") == t)
                               for t in sorted(set(r.get("type") for r in relations))},
            "isolated_entities": len(isolated),
        },
        "cases": {"total": len(cases), "synthetic": synthetic, "real": real, "approved": approved_cases},
        "knowledge_changes": {"total": len(changes)},
        "evaluations": {"total": len(evaluations)},
        "gaps": gaps,
        "sampling": {"documents": doc_samples, "chunks": chunk_samples},
        "checked_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds"),
    }
