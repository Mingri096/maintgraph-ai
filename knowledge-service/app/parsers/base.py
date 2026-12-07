"""文档解析统一数据模型。

解析器把任意格式文件转成 Section 列表；每个 Section 带标题、页码/单元格等定位信息，
每个 Block 带原文片段与可选表格结构。入库层据此生成「可追溯证据」。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Block:
    text: str
    kind: str = "text"  # text | table
    table: dict[str, Any] | None = None
    page_no: int | None = None


@dataclass
class Section:
    heading: str = ""
    page_no: int | None = None
    locator: dict[str, Any] = field(default_factory=dict)
    blocks: list[Block] = field(default_factory=list)


@dataclass
class ParsedDocument:
    doc_type: str
    parser: str
    sections: list[Section] = field(default_factory=list)
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def flat_sections(self) -> list[dict[str, Any]]:
        """展开成入库层使用的 [{heading, page_no, locator, text}]。"""
        out: list[dict[str, Any]] = []
        for sec in self.sections:
            parts = [b.text for b in sec.blocks if b.text.strip()]
            if not parts:
                continue
            out.append({
                "heading": sec.heading,
                "page_no": sec.page_no,
                "locator": dict(sec.locator),
                "text": "\n".join(parts),
                "blocks": [b for b in sec.blocks if b.text.strip()],
            })
        return out
