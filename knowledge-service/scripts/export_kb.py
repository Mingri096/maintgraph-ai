"""导出知识库为可外部分发/评测使用的 JSONL + 清单（设计说明书 4.4.3 知识库导出）。

用法：
    ../.venv/Scripts/python.exe -X utf8 scripts/export_kb.py
    ../.venv/Scripts/python.exe -X utf8 scripts/export_kb.py --out exports/kb.jsonl --include-stale
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

from app import db  # noqa: E402
from app.services.retrieval import knowledge_version  # noqa: E402


def export(out: Path, include_stale: bool = False, document_id: str | None = None) -> dict:
    db.init_db()
    where = []
    params: tuple = ()
    if not include_stale:
        where.append("d.stale=0")
    if document_id:
        where.append("d.id=?")
        params = (document_id,)
    cond = (" WHERE " + " AND ".join(where)) if where else ""
    rows = db.query(
        "SELECT c.id chunk_id, c.document_id, c.seq, c.heading, c.page_no, c.text, "
        "c.locator_json, c.chunk_type, c.review_status, "
        "d.title, d.doc_type, d.parser, d.version, d.page_count, d.status, d.needs_review, d.quality_json "
        "FROM document_chunk c JOIN asset_document d ON d.id=c.document_id"
        f"{cond} ORDER BY d.uploaded_at, c.seq",
        params,
    )
    ev_map: dict[str, list[str]] = {}
    for ev in db.query("SELECT id, chunk_id FROM evidence WHERE chunk_id IS NOT NULL"):
        ev_map.setdefault(ev["chunk_id"], []).append(ev["id"])

    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with out.open("w", encoding="utf-8") as f:
        for r in rows:
            locator = json.loads(r.pop("locator_json") or "{}")
            quality = json.loads(r.pop("quality_json") or "{}")
            f.write(json.dumps({
                "id": r["chunk_id"],
                "document": {
                    "id": r["document_id"], "title": r["title"], "doc_type": r["doc_type"],
                    "parser": r["parser"], "version": r["version"],
                    "page_count": r["page_count"], "quality": quality,
                },
                "heading": r["heading"], "page_no": r["page_no"],
                "locator": locator, "chunk_type": r["chunk_type"],
                "review_status": r["review_status"], "seq": r["seq"],
                "evidence_ids": ev_map.get(r["chunk_id"], []),
                "text": r["text"],
            }, ensure_ascii=False) + "\n")
            count += 1

    manifest = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "source_db": str(ROOT / "knowledge-service" / "data" / "maintgraph.db"),
        "knowledge_version": knowledge_version(),
        "include_stale": include_stale,
        "document_filter": document_id,
        "counts": {
            "documents": len({r["document_id"] for r in rows}),
            "chunks": count,
        },
        "chunks_path": str(out),
    }
    manifest_path = out.with_suffix(".manifest.json")
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "exports" / "knowledge_base.jsonl"))
    parser.add_argument("--include-stale", action="store_true")
    parser.add_argument("--document", default=None, help="仅导出指定文档 ID")
    args = parser.parse_args()
    manifest = export(Path(args.out), args.include_stale, args.document)
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
