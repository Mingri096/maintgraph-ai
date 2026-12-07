"""文档解析器注册与分发。"""
from __future__ import annotations

import os
from typing import Callable

from .base import Block, ParsedDocument, Section

Parser = Callable[[str], ParsedDocument]

SUPPORTED_EXTENSIONS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".doc": "docx",
    ".txt": "txt",
    ".md": "md",
    ".xlsx": "xlsx",
    ".xls": "xlsx",
    ".csv": "csv",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
}


def parse_document(path: str) -> ParsedDocument:
    ext = os.path.splitext(path)[1].lower()
    kind = SUPPORTED_EXTENSIONS.get(ext)
    if kind is None:
        raise ValueError(f"不支持的文件类型 {ext}（支持: {', '.join(sorted(SUPPORTED_EXTENSIONS))}）")
    if kind == "pdf":
        from .pdf_parser import parse_pdf
        return parse_pdf(path)
    if kind in ("txt", "md"):
        from .text_parser import parse_text
        return parse_text(path)
    if kind == "docx":
        from .docx_parser import parse_docx
        return parse_docx(path)
    if kind == "xlsx":
        from .xlsx_parser import parse_xlsx
        return parse_xlsx(path)
    if kind == "csv":
        from .csv_parser import parse_csv
        return parse_csv(path)
    if kind == "image":
        from .image_parser import parse_image
        return parse_image(path)
    raise ValueError(f"未实现的解析器: {kind}")
