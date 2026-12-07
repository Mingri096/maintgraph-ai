"""多模态资产入库：解析 → 结构切片 → 证据锚点 → 质量评估 → 检索索引。

支持 txt/md/pdf/docx/xlsx/csv/图片；PDF 使用内置原生解析器（字体 CMap 解码，
可拿到真实页码），表格按「表头 + 行窗口」切片，正文按块打包切片。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import pathlib
import uuid
from typing import Any

from .. import db
from ..parsers import SUPPORTED_EXTENSIONS, parse_document
from ..parsers.base import Block, ParsedDocument, Section
from ..textutil import normalize

MAX_CHUNK_CHARS = 520
TABLE_ROWS_PER_CHUNK = 5


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def supported(path: pathlib.Path) -> bool:
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def _table_chunks(sec: Section) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for block in sec.blocks:
        if block.kind != "table" or not block.table:
            continue
        columns = block.table.get("columns") or []
        rows = block.table.get("rows") or []
        header = " | ".join(str(c) for c in columns)
        locator = dict(sec.locator or {})
        locator.setdefault("heading", sec.heading)
        locator["kind"] = "table"
        for start in range(0, max(1, len(rows)), TABLE_ROWS_PER_CHUNK):
            window = rows[start:start + TABLE_ROWS_PER_CHUNK]
            body = "\n".join(" | ".join(str(c) for c in row) for row in window)
            text = (f"[表格] {header}\n{body}" if header else f"[表格]\n{body}").strip()
            loc = dict(locator)
            loc["table_row_start"] = start + 1
            loc["table_row_end"] = start + len(window)
            out.append({
                "heading": sec.heading,
                "page_no": block.page_no or sec.page_no,
                "locator": loc,
                "text": text,
                "chunk_type": "table",
            })
    return out


def _prose_chunks(sec: Section) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    buf: list[str] = []
    size = 0
    first_page: int | None = None
    for block in sec.blocks:
        if block.kind == "table" and block.table:
            continue
        text = normalize(block.text)
        if not text:
            continue
        if buf and size + len(text) + 1 > MAX_CHUNK_CHARS:
            out.append({
                "heading": sec.heading,
                "page_no": first_page or sec.page_no,
                "locator": {"kind": "text", "heading": sec.heading, "page": first_page or sec.page_no,
                            "block": block.kind},
                "text": " ".join(buf),
                "chunk_type": "text",
            })
            buf = []
            size = 0
        if not buf:
            first_page = block.page_no or sec.page_no
        buf.append(text)
        size += len(text) + 1
    if buf:
        out.append({
            "heading": sec.heading,
            "page_no": first_page or sec.page_no,
            "locator": {"kind": "text", "heading": sec.heading, "page": first_page or sec.page_no},
            "text": " ".join(buf),
            "chunk_type": "text",
        })
    return out


def parse_to_chunks(path: pathlib.Path) -> tuple[ParsedDocument, list[dict[str, Any]]]:
    doc = parse_document(str(path))
    chunks: list[dict[str, Any]] = []
    for sec in doc.sections:
        chunks.extend(_table_chunks(sec))
        chunks.extend(_prose_chunks(sec))
    return doc, chunks


def _locator_text(title: str, chunk: dict[str, Any]) -> str:
    loc = chunk.get("locator") or {}
    page = chunk.get("page_no")
    if chunk.get("chunk_type") == "table":
        sheet = loc.get("sheet") or loc.get("heading") or ""
        row_start, row_end = loc.get("table_row_start"), loc.get("table_row_end")
        parts = [title]
        if page:
            parts.append(f"第{page}页")
        if loc.get("sheet"):
            parts.append(f"工作表「{loc['sheet']}」")
        if row_start and row_end:
            parts.append(f"表第{row_start}-{row_end}行")
        elif loc.get("row_start"):
            parts.append(f"CSV 第{loc['row_start']}-{loc.get('row_end', loc['row_start'])}行")
        if sheet and sheet != title:
            parts.append(str(sheet))
        return " · ".join(parts)
    parts = [title]
    if page:
        parts.append(f"第{page}页")
    if chunk.get("heading"):
        parts.append(str(chunk["heading"]))
    if loc.get("sheet"):
        parts.append(f"工作表「{loc['sheet']}」")
    return " · ".join(parts)


def _quality(doc: ParsedDocument, chunks: list[dict[str, Any]]) -> dict[str, Any]:
    flat = doc.flat_sections()
    raw_chars = sum(len(f["text"]) for f in flat)
    chunk_chars = sum(len(c["text"]) for c in chunks)
    return {
        "parser": doc.parser,
        "sections": len(doc.sections),
        "flat_sections": len(flat),
        "pages": doc.page_count,
        "raw_chars": raw_chars,
        "chunk_chars": chunk_chars,
        "coverage": round(min(1.0, chunk_chars / raw_chars), 3) if raw_chars else 0.0,
        "chunk_count": len(chunks),
        "table_chunks": sum(1 for c in chunks if c["chunk_type"] == "table"),
        "warnings": list(doc.warnings),
    }


def parse_file(path: pathlib.Path, doc_type: str | None = None) -> list[dict[str, Any]]:
    """兼容旧接口：返回宽表格式切片列表。"""
    _, chunks = parse_to_chunks(path)
    return chunks


def ingest_file(
    equipment_id: str,
    path: pathlib.Path,
    title: str | None = None,
    doc_type: str | None = None,
    version: str = "v1",
) -> dict[str, Any]:
    path = pathlib.Path(path)
    if not supported(path):
        raise ValueError(f"暂不支持的文档类型：{path.suffix}（支持 {', '.join(sorted(SUPPORTED_EXTENSIONS))}）")
    sha = sha256_file(path)
    existing = db.query_one(
        "SELECT id, stale FROM asset_document WHERE equipment_id=? AND sha256=?",
        (equipment_id, sha),
    )
    if existing:
        return {"document_id": existing["id"], "duplicate": True, "chunks": 0, "evidence": 0,
                "needs_review": 0, "warnings": []}

    doc_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
    doc, chunks = parse_to_chunks(path)
    quality = _quality(doc, chunks)
    warnings = list(doc.warnings)
    needs_review = 1 if warnings else 0
    if not chunks:
        warnings.append("未解析出可用文本，已标记人工核验（图片类文档可能需要 OCR 或人工补充图注）")
        needs_review = 1

    final_title = title or path.stem
    now_ts = now()

    # 同设备同标题的旧版本 → 标记 stale（保留可追溯，检索时降权/排除）
    old = db.query_one(
        "SELECT id FROM asset_document WHERE equipment_id=? AND title=? AND doc_type=? AND stale=0 AND sha256<>?",
        (equipment_id, final_title, doc.doc_type, sha),
    )
    superseded = None
    if old:
        superseded = old["id"]
        db.execute("UPDATE asset_document SET stale=1, updated_at=? WHERE id=?", (now_ts, old["id"]))

    db.insert("asset_document", {
        "id": doc_id, "equipment_id": equipment_id, "title": final_title,
        "filename": path.name, "doc_type": doc.doc_type, "version": version,
        "status": "needs_review" if needs_review else "indexed", "sha256": sha,
        "page_count": doc.page_count, "stale": 0, "uploaded_at": now_ts,
        "parser": doc.parser, "parse_warnings_json": db.dumps(warnings),
        "quality_json": db.dumps(quality), "needs_review": needs_review,
        "updated_at": now_ts,
    })

    chunk_total = 0
    ev_total = 0
    char_cursor = 0
    for chunk in chunks:
        text = chunk["text"].strip()
        if not text:
            continue
        chunk_id = f"{doc_id}-C{chunk_total + 1:04d}"
        start = char_cursor
        char_cursor += len(text)
        db.insert("document_chunk", {
            "id": chunk_id, "document_id": doc_id, "seq": chunk_total,
            "heading": chunk.get("heading") or "", "page_no": chunk.get("page_no"),
            "text": text, "char_start": start, "char_end": char_cursor,
            "locator_json": db.dumps(chunk.get("locator") or {}),
            "chunk_type": chunk.get("chunk_type", "text"),
            "review_status": "auto",
        })
        db.insert("evidence", {
            "id": f"EV-{doc_id}-{chunk_total + 1:04d}", "source_type": "document",
            "source_id": doc_id, "document_id": doc_id, "chunk_id": chunk_id,
            "case_id": None,
            "locator": _locator_text(final_title, chunk),
            "snippet": text[:160], "confidence": 0.7 if needs_review else 0.85,
            "created_at": now_ts,
        })
        chunk_total += 1
        ev_total += 1

    if superseded:
        db.execute("UPDATE asset_document SET updated_at=? WHERE id=?", (now_ts, superseded))
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": "system", "action": "asset_ingested",
        "target_type": "asset_document", "target_id": doc_id,
        "payload_json": db.dumps({
            "chunks": chunk_total, "sections": len(doc.sections), "parser": doc.parser,
            "needs_review": needs_review, "superseded": superseded,
        }),
        "created_at": now_ts,
    })
    from .retrieval import ensure_index
    ensure_index()
    return {
        "document_id": doc_id, "duplicate": False, "chunks": chunk_total,
        "evidence": ev_total, "needs_review": needs_review, "warnings": warnings,
        "quality": quality, "superseded": superseded, "parser": doc.parser,
    }


def ingest_paths(
    equipment_id: str,
    paths: list[pathlib.Path | str],
    version: str = "v1",
) -> dict[str, Any]:
    """批量入库（服务端已有文件/演示语料），返回任务记录。"""
    job_id = f"JOB-{uuid.uuid4().hex[:10].upper()}"
    started = now()
    db.insert("ingest_job", {
        "id": job_id, "equipment_id": equipment_id, "status": "running",
        "total": len(paths), "processed": 0, "failed": 0,
        "document_ids_json": "[]", "errors_json": "[]", "created_at": started,
    })
    doc_ids: list[str] = []
    errors: list[dict[str, str]] = []
    for raw in paths:
        path = pathlib.Path(raw)
        try:
            result = ingest_file(equipment_id, path, version=version)
            doc_ids.append(result["document_id"])
        except Exception as exc:  # noqa: BLE001 - 单个文件失败不影响批次其余文件
            errors.append({"file": str(path), "error": str(exc)})
    status = "completed" if not errors else ("failed" if not doc_ids else "partial")
    finished = now()
    db.execute(
        "UPDATE ingest_job SET status=?, processed=?, failed=?, document_ids_json=?, errors_json=?, finished_at=? WHERE id=?",
        (status, len(doc_ids), len(errors), db.dumps(doc_ids), db.dumps(errors), finished, job_id),
    )
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": "system", "action": "assets_batch_ingested",
        "target_type": "ingest_job", "target_id": job_id,
        "payload_json": db.dumps({"total": len(paths), "ok": len(doc_ids), "failed": len(errors)}),
        "created_at": finished,
    })
    return {"job_id": job_id, "status": status, "documents": doc_ids, "errors": errors}


def ingest_text(equipment_id: str, title: str, text: str, doc_type: str = "manual") -> dict[str, Any]:
    tmp_dir = pathlib.Path(__file__).resolve().parents[2] / "data" / "uploads" / "_seed"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in title)[:40] or "seed"
    path = tmp_dir / f"{safe}.txt"
    path.write_text(text, encoding="utf-8")
    return ingest_file(equipment_id, path, title=title, doc_type=doc_type)
