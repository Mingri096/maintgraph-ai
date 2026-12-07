"""图像解析器：提取 PNG tEXt/zTXt/iTXt 与 JPEG EXIF 中的说明文字。

本机未安装 OCR 引擎，图像中的栅格文字无法离线识别；因此解析器只负责
「元数据文本」与「人工核验标记」，不伪造图像内容。无文本的图像会在
warnings 中标记 needs_ocr，入库后进入人工核验队列。
"""
from __future__ import annotations

import zlib
from pathlib import Path
from typing import Any

from PIL import Image

from .base import Block, ParsedDocument, Section


def _png_texts(data: bytes) -> dict[str, str]:
    out: dict[str, str] = {}
    pos = 8
    while pos + 8 <= len(data):
        length = int.from_bytes(data[pos:pos + 4], "big")
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        try:
            if ctype == b"tEXt":
                if b"\x00" in chunk:
                    key, val = chunk.split(b"\x00", 1)
                    out.setdefault(key.decode("latin-1"), val.decode("latin-1"))
            elif ctype == b"zTXt":
                key, rest = chunk.split(b"\x00", 1)
                out.setdefault(key.decode("latin-1"), zlib.decompress(rest[1:]).decode("latin-1"))
            elif ctype == b"iTXt":
                key, rest = chunk.split(b"\x00", 1)
                flag, rest2 = rest[0], rest[2:]
                lang, _, rest3 = rest2.partition(b"\x00")
                trans, _, body = rest3.partition(b"\x00")
                text = zlib.decompress(body).decode("utf-8") if flag else body.decode("utf-8")
                out.setdefault(key.decode("latin-1"), text)
            elif ctype == b"IEND":
                break
        except Exception:  # noqa: BLE001 - 元数据损坏不应阻断入库
            pass
        pos += 12 + length
    return out


def _exif_texts(img: Image.Image) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        exif = img.getexif()
    except Exception:  # noqa: BLE001
        return out
    mapping = {270: "ImageDescription", 305: "Software", 315: "Artist", 37510: "UserComment"}
    for tag, name in mapping.items():
        value = exif.get(tag)
        if isinstance(value, bytes):
            try:
                if value.startswith(b"UNICODE\x00"):
                    out[name] = value[8:].decode("utf-16-be")
                else:
                    out[name] = value.decode("utf-8", "replace")
            except UnicodeDecodeError:
                out[name] = value.decode("latin-1", "replace")
        elif isinstance(value, str):
            out[name] = value
    return out


def parse_image(path: str) -> ParsedDocument:
    p = Path(path)
    with Image.open(p) as img:
        metadata: dict[str, Any] = {
            "path": str(p),
            "format": img.format,
            "width": img.width,
            "height": img.height,
            "mode": img.mode,
        }
        texts: dict[str, str] = {}
        if img.format == "PNG":
            texts.update(_png_texts(p.read_bytes()))
        texts.update({k: v for k, v in _exif_texts(img).items() if v})

    caption = "\n".join(
        f"{k}：{v}" for k, v in texts.items() if k in ("Title", "Description", "ImageDescription", "Comment", "UserComment")
    )
    warnings: list[str] = []
    sections: list[Section] = []
    if caption.strip():
        sections.append(
            Section(
                heading=texts.get("Title") or p.stem,
                page_no=None,
                locator={"image": p.name, "width": metadata["width"], "height": metadata["height"]},
                blocks=[Block(text=caption.strip(), kind="image", page_no=None)],
            )
        )
    else:
        warnings.append(
            "图像中未找到可提取的说明文本（OCR 未启用），已标记人工核验；请人工补充图注或挂接 OCR 后重建"
        )
        metadata["needs_manual_review"] = True
    return ParsedDocument(
        doc_type="image",
        parser="pil-meta",
        sections=sections,
        page_count=None,
        warnings=warnings,
        metadata=metadata,
    )
