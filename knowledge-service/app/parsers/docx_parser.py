"""Word (.docx) 解析器：按文档流顺序提取段落与表格，按标题分节并尽力估算页码。

页码说明：docx 不保存排版结果，这里以显式分页符（含段前分页）累计页号，
属于「最小可用」的页码定位；精确页码需转 PDF/Render 后再解析。
"""
from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from .base import Block, ParsedDocument, Section

_W_PAGE_TYPE = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type"


def _has_page_break(paragraph: Paragraph) -> bool:
    if paragraph.paragraph_format.page_break_before:
        return True
    for run in paragraph.runs:
        for br in run._element.findall(".//" + qn("w:br")):
            if br.get(_W_PAGE_TYPE) == "page":
                return True
    return False


def _cell_text(cell) -> str:
    return " ".join(p.text.strip() for p in cell.paragraphs if p.text.strip())


def _table_block(table: Table, seq: int, page: int) -> Block:
    rows: list[list[str]] = []
    for row in table.rows:
        cells = [_cell_text(c) for c in row.cells]
        # 合并单元格会重复同一文本，去掉连续重复
        dedup = []
        for cell in cells:
            if dedup and cell == dedup[-1]:
                continue
            dedup.append(cell)
        if any(dedup):
            rows.append(dedup)
    columns = rows[0] if rows else []
    body_rows = rows[1:] if len(rows) > 1 else []
    return Block(
        text="\n".join("\t".join(r) for r in rows),
        kind="table",
        table={"columns": columns, "rows": body_rows, "index": seq},
        page_no=page,
    )


def parse_docx(path: str) -> ParsedDocument:
    doc = Document(path)
    sections: list[Section] = []
    page = 1
    table_seq = 0
    current = Section(heading=Path(path).stem, page_no=1, locator={"paragraph": 1})

    body = doc.element.body
    para_idx = 0
    for child in body.iterchildren():
        tag = child.tag
        if tag == qn("w:p"):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if _has_page_break(para):
                page += 1
            if not text:
                continue
            style_id = (para.style.style_id or "") if para.style else ""
            level = int(style_id[-1]) if style_id.lower().startswith("heading") and style_id[-1].isdigit() else 0
            if level:
                if current.blocks:
                    sections.append(current)
                current = Section(
                    heading=text,
                    page_no=page,
                    locator={"paragraph": para_idx, "style": para.style.name},
                )
            else:
                current.blocks.append(Block(text=text, kind="text", page_no=page))
            para_idx += 1
        elif tag == qn("w:tbl"):
            table_seq += 1
            current.blocks.append(_table_block(Table(child, doc), table_seq, page))
    sections.append(current)

    cp = doc.core_properties
    metadata = {
        "title": cp.title or "",
        "author": cp.author or "",
        "subject": cp.subject or "",
        "keywords": cp.keywords or "",
        "created": cp.created.isoformat() if cp.created else "",
        "modified": cp.modified.isoformat() if cp.modified else "",
    }
    return ParsedDocument(
        doc_type="docx",
        parser="python-docx",
        sections=sections,
        page_count=page,
        warnings=[],
        metadata=metadata | {"page_estimation": "explicit_page_breaks"},
    )
