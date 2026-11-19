"""资产入库：解析 txt/md/docx（PDF 留接口），按标题/页码切片并生成证据锚点。"""
from __future__ import annotations

import datetime as dt
import hashlib
import pathlib
import re
import uuid
from typing import Any

from .. import db
from ..textutil import chunk_text, normalize

PAGE_RE = re.compile(r"^\s*(?:\[PAGE\s*(\d+)\]|---\s*第?\s*(\d+)\s*页\s*---)\s*$")
HEADING_RE = re.compile(r"^\s*(#{1,4})\s+(.+?)\s*$")
SUBSECTION_RE = re.compile(r"^\s*\d+(?:\.\d+)+\s+\S")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def _parse_txt(text: str) -> list[dict[str, Any]]:
    """返回节列表：{heading, page, paragraphs[]}。

    `# 3 常见故障与排查` 是一级节；`3.1 主轴周期性异响` 这类编号小节单独成节，
    标题写成「父节 · 小节」，让证据锚点精确到小节、每小节一个 chunk。
    """
    sections: list[dict[str, Any]] = []
    cur = {"heading": "正文", "page": 1, "paragraphs": []}
    top_heading = "正文"
    for raw in text.splitlines():
        line = raw.rstrip()
        m = PAGE_RE.match(line)
        if m:
            sections.append(cur)
            cur = {"heading": top_heading, "page": int(m.group(1) or m.group(2)), "paragraphs": []}
            continue
        h = HEADING_RE.match(line)
        if h:
            if cur["paragraphs"]:
                sections.append(cur)
            top_heading = h.group(2).strip()
            cur = {"heading": top_heading, "page": cur["page"], "paragraphs": []}
            continue
        if SUBSECTION_RE.match(line):
            if cur["paragraphs"]:
                sections.append(cur)
            heading = f"{top_heading} · {line.strip()}"
            cur = {"heading": heading, "page": cur["page"], "paragraphs": []}
            continue
        if line.strip():
            cur["paragraphs"].append(line.strip())
    if cur["paragraphs"] or not sections:
        sections.append(cur)
    return sections


def _parse_docx(path: pathlib.Path) -> list[dict[str, Any]]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(str(path))
    sections: list[dict[str, Any]] = []
    cur = {"heading": "正文", "page": 1, "paragraphs": []}
    char_pos = 0
    for block in doc.element.body.iterchildren():
        tag = block.tag.split("}")[-1]
        if tag == "p":
            para = Paragraph(block, doc)
            text = normalize(para.text)
            if not text:
                continue
            style = (para.style.name or "") if para.style is not None else ""
            if style.lower().startswith("heading") or style.startswith("标题"):
                if cur["paragraphs"]:
                    sections.append(cur)
                cur = {"heading": text, "page": cur["page"], "paragraphs": []}
                continue
            page = max(1, char_pos // 1600 + 1)
            cur["paragraphs"].append(text)
            char_pos += len(text)
        elif tag == "tbl":
            table = Table(block, doc)
            rows = []
            for row in table.rows:
                cells = [normalize(c.text) for c in row.cells]
                if any(cells):
                    rows.append(" | ".join(cells))
            if rows:
                cur["paragraphs"].append("[表格]\n" + "\n".join(rows))
    if cur["paragraphs"]:
        sections.append(cur)
    return sections


def parse_file(path: pathlib.Path, doc_type: str) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".docx":
        return _parse_docx(path)
    if suffix in (".txt", ".md", ".markdown", ""):
        return _parse_txt(path.read_text(encoding="utf-8", errors="replace"))
    raise ValueError(f"暂不支持的文档类型：{suffix}（MVP 支持 .txt/.md/.docx，PDF 接口预留）")


def ingest_file(
    equipment_id: str,
    path: pathlib.Path,
    title: str | None = None,
    doc_type: str | None = None,
    version: str = "v1",
) -> dict[str, Any]:
    sha = sha256_file(path)
    existing = db.query_one(
        "SELECT id FROM asset_document WHERE equipment_id=? AND sha256=?",
        (equipment_id, sha),
    )
    if existing:
        return {"document_id": existing["id"], "duplicate": True, "chunks": 0, "evidence": 0}

    doc_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
    doc_type = doc_type or path.suffix.lstrip(".").lower() or "txt"
    sections = parse_file(path, doc_type)

    db.insert("asset_document", {
        "id": doc_id, "equipment_id": equipment_id, "title": title or path.stem,
        "filename": path.name, "doc_type": doc_type, "version": version,
        "status": "indexed", "sha256": sha, "page_count": None,
        "stale": 0, "uploaded_at": now(),
    })

    chunk_total, ev_total = 0, 0
    char_cursor = 0
    for sec in sections:
        heading = sec["heading"]
        page_no = sec["page"]
        for idx, text in enumerate(chunk_text(sec["paragraphs"])):
            chunk_id = f"{doc_id}-C{chunk_total + 1:04d}"
            start = char_cursor
            char_cursor += len(text)
            db.insert("document_chunk", {
                "id": chunk_id, "document_id": doc_id, "seq": chunk_total,
                "heading": heading, "page_no": page_no, "text": text,
                "char_start": start, "char_end": char_cursor,
            })
            db.insert("evidence", {
                "id": f"EV-{doc_id}-{chunk_total + 1:04d}", "source_type": "document",
                "source_id": doc_id, "document_id": doc_id, "chunk_id": chunk_id,
                "case_id": None,
                "locator": f"{title or path.stem} · 第{page_no}页 · {heading}",
                "snippet": text[:160], "confidence": 0.85, "created_at": now(),
            })
            chunk_total += 1
            ev_total += 1

    db.execute(
        "UPDATE asset_document SET page_count=? WHERE id=?",
        (max((s["page"] for s in sections), default=1), doc_id),
    )
    db.insert("audit_log", {
        "id": f"AUD-{uuid.uuid4().hex[:10]}", "actor": "system", "action": "asset_ingested",
        "target_type": "asset_document", "target_id": doc_id,
        "payload_json": db.dumps({"chunks": chunk_total, "sections": len(sections)}),
        "created_at": now(),
    })
    from .retrieval import ensure_index
    ensure_index()
    return {"document_id": doc_id, "duplicate": False, "chunks": chunk_total, "evidence": ev_total}


def ingest_text(equipment_id: str, title: str, text: str, doc_type: str = "manual") -> dict[str, Any]:
    tmp_dir = pathlib.Path(__file__).resolve().parents[2] / "data" / "uploads" / "_seed"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^\w\-]+", "_", title)[:40] or "seed"
    path = tmp_dir / f"{safe}.txt"
    path.write_text(text, encoding="utf-8")
    return ingest_file(equipment_id, path, title=title, doc_type=doc_type)
