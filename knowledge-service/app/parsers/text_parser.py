"""纯文本 / Markdown 解析器。

规则：
- 行 `[PAGE n]` 表示分页标记，之后的块归属第 n 页；
- markdown `#`/`##`/`###` 与「第X章」「1 概述」「3.1 主轴」等编号行视为标题；
- 其余非空行作为正文块，逐行记录行号定位。
"""
from __future__ import annotations

import re
from pathlib import Path

from .base import Block, ParsedDocument, Section

_PAGE_MARKER = re.compile(r"^\[PAGE\s+(\d+)\]$", re.I)
_HEADING_NUM = re.compile(
    r"^(?:第[一二三四五六七八九十百零0-9]{1,4}[章节部篇]|附录\s*[A-Z一二三四五六七八九十]?"
    r"|\d{1,2}(?:\.\d{1,2}){0,3}\s+\S.{0,40}|[一二三四五六七八九十]{1,2}\s*[、.．]\s*\S.{0,40})$"
)


def _read_text(path: str) -> str:
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def parse_text(path: str) -> ParsedDocument:
    ext = Path(path).suffix.lower()
    text = _read_text(path)
    sections: list[Section] = []
    current = Section(heading=Path(path).stem, page_no=1, locator={"line": 1})
    page = 1
    lines = text.splitlines()
    for idx, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        m = _PAGE_MARKER.match(line)
        if m:
            page = int(m.group(1))
            continue
        is_md = line.startswith("#")
        if is_md or _HEADING_NUM.match(line):
            heading = line.lstrip("#").strip() if is_md else line
            if current.blocks or current.heading != Path(path).stem:
                sections.append(current)
            current = Section(heading=heading, page_no=page, locator={"line": idx})
            continue
        current.blocks.append(Block(text=line, kind="md" if is_md else "text", page_no=page))
    sections.append(current)

    return ParsedDocument(
        doc_type="md" if ext == ".md" else "txt",
        parser="text-native",
        sections=sections,
        page_count=page if page > 1 else None,
        warnings=[],
        metadata={"path": path, "line_count": len(lines)},
    )
