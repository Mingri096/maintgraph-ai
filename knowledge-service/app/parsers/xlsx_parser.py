"""Excel (.xlsx) 解析器：每个工作表产出一个表格块，首行视为表头。

说明：不评估公式（data_only=True 时取缓存值）；跨表关联关系由入库阶段按
「表头 + 行」生成实体，不在解析期推断。
"""
from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from .base import Block, ParsedDocument, Section


def _cell_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, dt.datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, dt.date):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:g}"
    return str(value).strip()


def parse_xlsx(path: str) -> ParsedDocument:
    wb = load_workbook(path, read_only=True, data_only=True)
    sections: list[Section] = []
    warnings: list[str] = []
    metadata: dict[str, Any] = {"sheets": list(wb.sheetnames), "path": path}

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        rows: list[list[str]] = []
        first_row = None
        for idx, row in enumerate(ws.iter_rows(values_only=True), 1):
            values = [_cell_str(v) for v in row]
            while values and not values[-1]:
                values.pop()
            if not any(values):
                continue
            if first_row is None:
                first_row = idx
            rows.append(values)
        if not rows:
            warnings.append(f"工作表「{sheet_name}」为空，已跳过")
            continue
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        columns = rows[0]
        body_rows = rows[1:]
        sections.append(
            Section(
                heading=f"{sheet_name}",
                page_no=None,
                locator={"sheet": sheet_name, "header_row": first_row or 1, "row_count": len(body_rows)},
                blocks=[
                    Block(
                        text="\n".join("\t".join(r) for r in body_rows) if body_rows else "\t".join(columns),
                        kind="table",
                        table={"columns": columns, "rows": body_rows},
                    )
                ],
            )
        )
    wb.close()
    if not sections:
        warnings.append("工作簿没有可入库的数据行")
    return ParsedDocument(
        doc_type="xlsx",
        parser="openpyxl",
        sections=sections,
        page_count=None,
        warnings=warnings,
        metadata=metadata,
    )
