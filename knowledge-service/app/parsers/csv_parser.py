"""CSV 解析器：首行表头，逐行记录原始行号用于证据定位。"""
from __future__ import annotations

import csv
import io
from pathlib import Path

from .base import Block, ParsedDocument, Section


def _read_text(path: str) -> str:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def parse_csv(path: str) -> ParsedDocument:
    text = _read_text(path)
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    rows: list[list[str]] = []
    for row in reader:
        row = [cell.strip() for cell in row]
        while row and not row[-1]:
            row.pop()
        if not row:
            continue
        rows.append(row)
    if not rows:
        return ParsedDocument(
            doc_type="csv",
            parser="python-csv",
            sections=[],
            page_count=None,
            warnings=["CSV 为空"],
            metadata={"path": path, "delimiter": getattr(dialect, "delimiter", ",")},
        )
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    columns, body_rows = rows[0], rows[1:]
    section = Section(
        heading=Path(path).stem,
        page_no=None,
        locator={"row_start": 2, "row_end": len(rows), "delimiter": getattr(dialect, "delimiter", ",")},
        blocks=[
            Block(
                text="\n".join("\t".join(r) for r in body_rows),
                kind="table",
                table={"columns": columns, "rows": body_rows},
            )
        ],
    )
    return ParsedDocument(
        doc_type="csv",
        parser="python-csv",
        sections=[section],
        page_count=None,
        warnings=[],
        metadata={"path": path, "delimiter": getattr(dialect, "delimiter", ","), "rows": len(body_rows)},
    )
