"""纯 Python PDF 解析器（零第三方依赖）。

支持：
  * 经典 xref 表、xref 流、/Prev 增量更新、损坏时回退为全文对象扫描；
  * 对象流 /ObjStm；FlateDecode / ASCIIHexDecode / ASCII85Decode 与 PNG Predictor；
  * 文本抽取：BT/ET、Tf/Td/TD/Tm/T*/TL/Tj/TJ/'/"、ToUnicode CMap（bfchar/bfrange）；
  * 按字号/编号模式识别标题，输出带页码的 Section；
  * 提取 PDF Info（Title/Author/Creator/Producer）。

不保证覆盖所有 PDF 特性（如缺 ToUnicode 的 CID 字体、扫描件）；遇到无法解码的字形
会记入 warnings，由入库层把 parse_status 标记为 parsed_with_warnings，进入人工核验队列。
"""
from __future__ import annotations

import re
import zlib
from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterator

from .base import Block, ParsedDocument, Section

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_PAGES = 500
WS = b" \t\r\n\f\x00"
DELIMS = b"()<>[]{}/%"
_NUM_RE = re.compile(rb"[+-]?(\d+\.?\d*|\.\d+)")
_KW_RE = re.compile(rb"[A-Za-z*'\"0-9]+")


class Ref:
    __slots__ = ("num", "gen")

    def __init__(self, num: int, gen: int = 0) -> None:
        self.num = num
        self.gen = gen

    def __repr__(self) -> str:
        return f"Ref({self.num},{self.gen})"


class Name(str):
    pass


class Stream:
    __slots__ = ("dict", "raw", "doc")

    def __init__(self, d: dict, raw: bytes, doc: "PDFDoc") -> None:
        self.dict = d
        self.raw = raw
        self.doc = doc

    def decode(self) -> bytes:
        return self.doc.decode_stream(self.dict, self.raw)


def _skip(data: bytes, pos: int) -> int:
    n = len(data)
    while pos < n:
        c = data[pos:pos + 1]
        if c in (b" ", b"\t", b"\r", b"\n", b"\f", b"\x00"):
            pos += 1
        elif c == b"%":
            while pos < n and data[pos:pos + 1] not in (b"\r", b"\n"):
                pos += 1
        else:
            break
    return pos


def parse_value(data: bytes, pos: int) -> tuple[Any, int]:
    pos = _skip(data, pos)
    if pos >= len(data):
        raise ValueError("eof")
    c = data[pos:pos + 1]
    if c == b"/":
        pos += 1
        start = pos
        while pos < len(data) and data[pos:pos + 1] not in WS and data[pos:pos + 1] not in DELIMS:
            pos += 1
        raw = data[start:pos].replace(b"#20", b" ").replace(b"#23", b"#")
        return Name(raw.decode("latin-1", "replace")), pos
    if c == b"(":
        return _read_literal_string(data, pos)
    if c == b"<":
        if data[pos + 1:pos + 2] == b"<":
            return _read_dict(data, pos + 2)
        raw_hex, pos = _read_hex_string(data, pos)
        return _hex_to_bytes(raw_hex), pos
    if c == b"[":
        arr = []
        pos += 1
        while True:
            pos = _skip(data, pos)
            if pos >= len(data):
                raise ValueError("array eof")
            if data[pos:pos + 1] == b"]":
                return arr, pos + 1
            val, pos = parse_value(data, pos)
            arr.append(val)
    if c in b"+-0123456789.":
        m = _NUM_RE.match(data, pos)
        if not m:
            raise ValueError("bad number")
        s = m.group(0)
        val: Any = float(s) if (b"." in s) else int(s)
        pos = m.end()
        # 可能是间接引用：N G R
        save = pos
        pos = _skip(data, pos)
        m2 = _NUM_RE.match(data, pos)
        if m2 and b"." not in m2.group(0):
            pos2 = _skip(data, m2.end())
            if data[pos2:pos2 + 1] == b"R":
                return Ref(int(val), int(m2.group(0))), pos2 + 1
        return val, save
    m = _KW_RE.match(data, pos)
    if m:
        kw = m.group(0).decode("latin-1")
        if kw == "true":
            return True, m.end()
        if kw == "false":
            return False, m.end()
        if kw == "null":
            return None, m.end()
        return ("kw", kw), m.end()
    raise ValueError(f"unexpected byte {data[pos:pos + 8]!r} at {pos}")


def _read_dict(data: bytes, pos: int) -> tuple[dict, int]:
    d: dict[str, Any] = {}
    while True:
        pos = _skip(data, pos)
        if pos >= len(data):
            raise ValueError("dict eof")
        if data[pos:pos + 2] == b">>":
            return d, pos + 2
        key, pos = parse_value(data, pos)
        if not isinstance(key, Name):
            raise ValueError("dict key not name")
        val, pos = parse_value(data, pos)
        d[str(key)] = val


def _read_literal_string(data: bytes, pos: int) -> tuple[bytes, int]:
    pos += 1
    depth = 1
    out = bytearray()
    while pos < len(data):
        c = data[pos]
        if c == 0x5C:  # backslash
            pos += 1
            if pos >= len(data):
                break
            e = data[pos]
            if e in b"nrtbf":
                out.append({0x6E: 10, 0x72: 13, 0x74: 9, 0x62: 8, 0x66: 12}[e])
                pos += 1
            elif e in b"01234567":
                j = pos
                oct_digits = b""
                while j < len(data) and len(oct_digits) < 3 and data[j] in b"01234567":
                    oct_digits += data[j:j + 1]
                    j += 1
                out.append(int(oct_digits, 8) & 0xFF)
                pos = j
            elif e in (10, 13):
                pos += 1
            else:
                out.append(e)
                pos += 1
            continue
        if c == 0x28:
            depth += 1
        elif c == 0x29:
            depth -= 1
            if depth == 0:
                return bytes(out), pos + 1
        out.append(c)
        pos += 1
    raise ValueError("string eof")


def _read_hex_string(data: bytes, pos: int) -> tuple[bytes, int]:
    pos += 1
    out = bytearray()
    while pos < len(data):
        c = data[pos:pos + 1]
        if c == b">":
            return bytes(out), pos + 1
        if c not in WS:
            out.append(c[0])
        pos += 1
    raise ValueError("hex eof")


def _hex_to_bytes(s: bytes) -> bytes:
    s = bytes(b for b in s if b not in WS)
    if len(s) % 2:
        s += b"0"
    try:
        return bytes(int(s[i:i + 2], 16) for i in range(0, len(s), 2))
    except ValueError:
        return b""


def _ascii85(data: bytes) -> bytes:
    data = re.sub(rb"\s", b"", data)
    if data.startswith(b"<~"):
        data = data[2:]
    if data.endswith(b"~>"):
        data = data[:-2]
    out = bytearray()
    group = []
    for ch in data:
        if ch == ord("z") and not group:
            out.extend(b"\x00\x00\x00\x00")
            continue
        if ch < 33 or ch > 117:
            continue
        group.append(ch - 33)
        if len(group) == 5:
            val = 0
            for g in group:
                val = val * 85 + g
            out.extend(val.to_bytes(4, "big") if val < 2 ** 32 else b"\x00" * 4)
            group = []
    if group:
        group += [84] * (5 - len(group))
        val = 0
        for g in group:
            val = val * 85 + g
        out.extend(val.to_bytes(4, "big")[:-1])
    return bytes(out)


# ---------------------------------------------------------------------------
# PDF 文档对象
# ---------------------------------------------------------------------------


class PDFDoc:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.xref: dict[int, tuple[int, int]] = {}
        self.trailer: dict[str, Any] = {}
        self.cache: dict[int, Any] = {}
        self.objstm: dict[int, Any] = {}
        self.objstm_loaded = False
        self.warnings: list[str] = []
        self.used_scan = False
        self._load()

    # -- 载入 -----------------------------------------------------------
    def _load(self) -> None:
        try:
            self._load_xref()
        except Exception as exc:  # 损坏或非常规 xref
            self.warnings.append(f"xref 解析失败({type(exc).__name__}:{exc})，改用全文扫描")
            self._scan_objects()
        if not self.trailer.get("Root"):
            self._scan_objects()
        if not self.trailer.get("Root"):
            raise ValueError("无法定位 PDF 根对象（不是有效的 PDF 文件）")

    def _load_xref(self) -> None:
        idx = self.data.rfind(b"startxref")
        if idx < 0:
            raise ValueError("缺少 startxref")
        tail = self.data[idx + 9:]
        m = re.search(rb"\d+", tail)
        if not m:
            raise ValueError("startxref 无偏移")
        off = int(m.group(0))
        seen: set[int] = set()
        first = True
        while off and off not in seen and 0 <= off < len(self.data):
            seen.add(off)
            pos = _skip(self.data, off)
            if self.data[pos:pos + 4] == b"xref":
                trailer = self._parse_xref_table(pos + 4)
                off = int(trailer.get("Prev", 0) or 0)
            else:
                obj = self.parse_indirect(pos)
                d = obj.dict if isinstance(obj, Stream) else obj
                if not isinstance(d, dict) or d.get("Type") != "XRef":
                    raise ValueError("startxref 指向非法对象")
                trailer = self._parse_xref_stream(obj)
                off = int(trailer.get("Prev", 0) or 0)
            if first:
                self.trailer.update({k: v for k, v in trailer.items()})
                first = False
            else:
                for k in ("Root", "Info"):
                    if k not in self.trailer and k in trailer:
                        self.trailer[k] = trailer[k]

    def _parse_xref_table(self, pos: int) -> dict:
        lines = []
        while True:
            pos = _skip(self.data, pos)
            if self.data[pos:pos + 7] == b"trailer":
                trailer_obj, pos = parse_value(self.data, pos + 7)
                return trailer_obj if isinstance(trailer_obj, dict) else {}
            m = re.match(rb"(\d+)\s+(\d+)", self.data[pos:pos + 40])
            if not m:
                raise ValueError("xref 表格式异常")
            start = int(m.group(1))
            count = int(m.group(2))
            pos = pos + m.end()
            for i in range(count):
                pos = _skip(self.data, pos)
                entry = self.data[pos:pos + 20]
                m2 = re.match(rb"(\d+)\s+(\d+)\s+([nf])", entry)
                if not m2:
                    raise ValueError("xref 条目异常")
                num = start + i
                if m2.group(3) == b"n":
                    self.xref.setdefault(num, (int(m2.group(1)), int(m2.group(2))))
                pos += m2.end()
            lines.append((start, count))

    def _parse_xref_stream(self, stream: Stream) -> dict:
        data = self.decode_stream(stream.dict, stream.raw)
        w = stream.dict.get("W") or [1, 2, 1]
        index = stream.dict.get("Index") or [0, stream.dict.get("Size", 0)]
        row_len = sum(w)
        pos = 0
        for i in range(0, len(index) - 1, 2):
            start, count = index[i], index[i + 1]
            for k in range(count):
                if pos + row_len > len(data):
                    return stream.dict
                row = data[pos:pos + row_len]
                pos += row_len
                fields = []
                p = 0
                for width in w:
                    if width == 0:
                        fields.append(1)
                    else:
                        fields.append(int.from_bytes(row[p:p + width], "big"))
                        p += width
                t = fields[0]
                if t == 1:
                    self.xref.setdefault(start + k, (fields[1], fields[2]))
        return stream.dict

    def _scan_objects(self) -> None:
        self.used_scan = True
        for m in re.finditer(rb"(?<![0-9])(\d+)\s+(\d+)\s+obj\b", self.data):
            num = int(m.group(1))
            if num not in self.xref:
                self.xref[num] = (m.start(), int(m.group(2)))
        if not self.trailer.get("Root"):
            for num, (off, _gen) in self.xref.items():
                try:
                    obj = self.parse_indirect(off)
                except Exception:
                    continue
                d = obj.dict if isinstance(obj, Stream) else obj
                if isinstance(d, dict) and d.get("Type") == "Catalog":
                    self.trailer["Root"] = Ref(num)
                    break
            for m in re.finditer(rb"trailer\s+<<", self.data):
                try:
                    t, _ = parse_value(self.data, m.end() - 2)
                    if isinstance(t, dict) and t.get("Root"):
                        self.trailer.update(t)
                        break
                except Exception:
                    continue

    # -- 对象 -----------------------------------------------------------
    def parse_indirect(self, pos: int) -> Any:
        pos = _skip(self.data, pos)
        m = re.match(rb"(\d+)\s+(\d+)\s+obj", self.data[pos:pos + 64])
        if not m:
            raise ValueError("不是间接对象")
        val, after = parse_value(self.data, pos + m.end())
        if isinstance(val, dict):
            p = _skip(self.data, after)
            if self.data[p:p + 6] == b"stream":
                return Stream(val, self._raw_stream_from(val, p + 6), self)
        return val

    def get_object(self, num: int) -> Any:
        if num in self.cache:
            return self.cache[num]
        self.cache[num] = None
        if num not in self.xref:
            self._load_objstm()
        if num in self.objstm:
            val = self.objstm[num]
            self.cache[num] = val
            return val
        if num not in self.xref:
            return None
        off, _gen = self.xref[num]
        result = self.parse_indirect(off)
        self.cache[num] = result
        return result

    def _raw_stream_from(self, d: dict, start: int) -> bytes:
        if self.data[start:start + 2] == b"\r\n":
            start += 2
        elif self.data[start:start + 1] in (b"\r", b"\n"):
            start += 1
        length = self.resolve(d.get("Length"))
        if isinstance(length, int) and length >= 0 and start + length <= len(self.data):
            end = start + length
            if self.data[end:end + 20].lstrip().startswith(b"endstream"):
                return self.data[start:end]
        end = self.data.find(b"endstream", start)
        if end < 0:
            return self.data[start:]
        return self.data[start:end].rstrip(b"\r\n")

    def resolve(self, obj: Any, depth: int = 0) -> Any:
        if depth > 30:
            return None
        if isinstance(obj, Ref):
            return self.get_object(obj.num)
        return obj

    def _load_objstm(self) -> None:
        if self.objstm_loaded:
            return
        self.objstm_loaded = True
        candidates = list(self.xref.items())
        found = False
        for num, (off, _gen) in candidates:
            try:
                obj = self.parse_indirect(off)
            except Exception:
                continue
            d = obj.dict if isinstance(obj, Stream) else obj
            if isinstance(d, dict) and d.get("Type") == "ObjStm":
                try:
                    self._expand_objstm(obj if isinstance(obj, Stream) else Stream(d, b"", self))
                    found = True
                except Exception:
                    continue
        if not found:
            self.warnings.append("未找到对象流/或对象流解析失败")

    def _expand_objstm(self, stream: Stream) -> None:
        data = self.decode_stream(stream.dict, stream.raw)
        n = int(self.resolve(stream.dict.get("N", 0)) or 0)
        first = int(self.resolve(stream.dict.get("First", 0)) or 0)
        header = data[:first].split()
        pairs = [(int(header[i]), int(header[i + 1])) for i in range(0, min(len(header), 2 * n), 2)]
        for objnum, rel in pairs:
            try:
                val, _ = parse_value(data, first + rel)
                self.objstm[objnum] = val
            except Exception:
                continue

    # -- 流解码 ---------------------------------------------------------
    def decode_stream(self, d: dict, raw: bytes) -> bytes:
        filters = self.resolve(d.get("Filter"))
        parms = self.resolve(d.get("DecodeParms"))
        if filters is None:
            return raw
        if not isinstance(filters, list):
            filters = [filters]
        if not isinstance(parms, list):
            parms = [parms] * len(filters)
        data = raw
        for i, f in enumerate(filters):
            fname = str(self.resolve(f))
            p = self.resolve(parms[i]) if i < len(parms) else None
            if fname in ("FlateDecode", "Fl"):
                data = self._inflate(data)
            elif fname in ("ASCIIHexDecode", "AHx"):
                data = _hex_to_bytes(data.split(b">")[0])
            elif fname in ("ASCII85Decode", "A85"):
                data = _ascii85(data)
            else:
                self.warnings.append(f"未支持的流过滤器 {fname}")
                return data
            if isinstance(p, dict) and int(self.resolve(p.get("Predictor", 1)) or 1) >= 10:
                data = self._png_predictor(data, p)
        return data

    def _inflate(self, data: bytes) -> bytes:
        try:
            return zlib.decompress(data)
        except zlib.error:
            obj = zlib.decompressobj()
            try:
                return obj.decompress(data)
            except zlib.error:
                return b""

    def _png_predictor(self, data: bytes, parms: dict) -> bytes:
        colors = int(self.resolve(parms.get("Colors", 1)) or 1)
        bpc = int(self.resolve(parms.get("BitsPerComponent", 8)) or 8)
        columns = int(self.resolve(parms.get("Columns", 1)) or 1)
        bpp = max(1, colors * bpc // 8)
        row_len = columns * bpp
        out = bytearray()
        prev = bytearray(row_len)
        pos = 0
        while pos < len(data):
            ft = data[pos]
            pos += 1
            row = bytearray(data[pos:pos + row_len])
            pos += row_len
            if ft == 1:
                for i in range(bpp, len(row)):
                    row[i] = (row[i] + row[i - bpp]) & 0xFF
            elif ft == 2:
                for i in range(len(row)):
                    row[i] = (row[i] + prev[i]) & 0xFF
            elif ft == 3:
                for i in range(len(row)):
                    left = row[i - bpp] if i >= bpp else 0
                    row[i] = (row[i] + ((left + prev[i]) // 2)) & 0xFF
            elif ft == 4:
                for i in range(len(row)):
                    a = row[i - bpp] if i >= bpp else 0
                    b = prev[i]
                    c = prev[i - bpp] if i >= bpp else 0
                    p = a + b - c
                    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                    pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                    row[i] = (row[i] + pr) & 0xFF
            out.extend(row)
            prev = row
        return bytes(out)

    # -- 页面 -----------------------------------------------------------
    def pages(self) -> list[dict]:
        root = self.resolve(self.trailer.get("Root"))
        if not isinstance(root, dict):
            raise ValueError("无 /Root 字典")
        pages_node = self.resolve(root.get("Pages"))
        result: list[dict] = []
        if isinstance(pages_node, dict):
            self._walk_pages(pages_node, {}, result)
        if not result:
            # 回退：扫描所有 /Type /Page
            for num in list(self.xref):
                obj = self.get_object(num)
                d = obj.dict if isinstance(obj, Stream) else obj
                if isinstance(d, dict) and d.get("Type") == "Page":
                    result.append({"page": d, "resources": self.resolve(d.get("Resources"))})
        return result[:MAX_PAGES]

    def _walk_pages(self, node: dict, inherited: dict, out: list[dict]) -> None:
        node = self.resolve(node)
        if not isinstance(node, dict):
            return
        resources = self.resolve(node.get("Resources")) or inherited.get("Resources")
        kids = self.resolve(node.get("Kids"))
        if isinstance(kids, list):
            for kid in kids:
                self._walk_pages(self.resolve(kid), {"Resources": resources}, out)
            return
        if node.get("Type") == "Page":
            out.append({"page": node, "resources": resources})

    def metadata(self) -> dict[str, str]:
        info = self.resolve(self.trailer.get("Info"))
        meta: dict[str, str] = {}
        if isinstance(info, dict):
            for key in ("Title", "Author", "Creator", "Producer", "Subject", "Keywords"):
                val = self.resolve(info.get(key))
                if isinstance(val, bytes):
                    meta[key] = _decode_text_bytes(val)
                elif isinstance(val, str):
                    meta[key] = val
        return meta


def _decode_text_bytes(raw: bytes) -> str:
    """PDF 文本串解码：优先 UTF-16BE(BOM)，再试 UTF-8 / GB18030 / Latin-1。"""
    if raw.startswith(b"\xfe\xff"):
        try:
            return raw[2:].decode("utf-16-be")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            return text
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("latin-1", "replace")


# ---------------------------------------------------------------------------
# ToUnicode CMap
# ---------------------------------------------------------------------------


class CMap:
    def __init__(self, data: bytes) -> None:
        self.map: dict[int, str] = {}
        self.code_len = 2
        self._parse(data)

    def _parse(self, data: bytes) -> None:
        m = re.search(rb"begincodespacerange(.*?)endcodespacerange", data, re.S)
        if m:
            first = re.search(rb"<([0-9A-Fa-f]+)>", m.group(1))
            if first:
                self.code_len = max(1, len(first.group(1)) // 2)
        for block in re.finditer(rb"beginbfchar(.*?)endbfchar", data, re.S):
            for src, dst in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", block.group(1)):
                code = int(src, 16)
                self.map[code] = _utf16_hex(dst)
        for block in re.finditer(rb"beginbfrange(.*?)endbfrange", data, re.S):
            body = block.group(1)
            for m2 in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", body):
                lo, hi = int(m2.group(1), 16), int(m2.group(2), 16)
                base = _utf16_hex(m2.group(3))
                if len(base) == 1 and hi - lo < 65536:
                    for i, cp in enumerate(range(lo, hi + 1)):
                        self.map[cp] = chr(ord(base) + i)
                else:
                    for cp in range(lo, hi + 1):
                        self.map[cp] = base
            for m2 in re.finditer(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*\[(.+?)\]", body, re.S):
                lo, hi = int(m2.group(1), 16), int(m2.group(2), 16)
                arr = re.findall(rb"<([0-9A-Fa-f]+)>", m2.group(3))
                for i, dst in enumerate(arr):
                    if lo + i <= hi:
                        self.map[lo + i] = _utf16_hex(dst)

    def decode(self, raw: bytes) -> str:
        out: list[str] = []
        step = self.code_len
        for i in range(0, len(raw) - step + 1, step):
            code = int.from_bytes(raw[i:i + step], "big")
            ch = self.map.get(code)
            if ch is not None:
                out.append(ch)
        return "".join(out)


def _utf16_hex(hexbytes: bytes) -> str:
    try:
        s = bytes.fromhex(hexbytes.decode() if isinstance(hexbytes, str) else hexbytes.decode("latin-1"))
    except ValueError:
        return ""
    try:
        text = s.decode("utf-16-be", "replace")
    except Exception:
        return ""
    return text


# ---------------------------------------------------------------------------
# 字体解码
# ---------------------------------------------------------------------------

_WINANSI_EXTRA = {
    0x80: "€", 0x82: "‚", 0x83: "ƒ", 0x84: "„", 0x85: "…", 0x86: "†", 0x87: "‡",
    0x88: "ˆ", 0x89: "‰", 0x8A: "Š", 0x8B: "‹", 0x8C: "Œ", 0x8E: "Ž", 0x91: "‘",
    0x92: "’", 0x93: "“", 0x94: "”", 0x95: "•", 0x96: "–", 0x97: "—", 0x98: "˜",
    0x99: "™", 0x9A: "š", 0x9B: "›", 0x9C: "œ", 0x9E: "ž", 0xA0: " ",
}


class FontDecoder:
    def __init__(self, font: dict, doc: PDFDoc) -> None:
        self.doc = doc
        self.font = font if isinstance(font, dict) else {}
        self.subtype = str(doc.resolve(self.font.get("Subtype")) or "")
        self.unmapped = 0
        self.cmap: CMap | None = None
        self.encoding = str(doc.resolve(self.font.get("Encoding")) or "")
        tu = doc.resolve(self.font.get("ToUnicode"))
        if isinstance(tu, Stream):
            self.cmap = CMap(tu.decode())
        elif isinstance(tu, dict):
            self.cmap = None

    def decode(self, raw: bytes) -> str:
        if self.cmap is not None:
            return self._decode_cmap(raw)
        if self.subtype == "Type0":
            return self._decode_identity_fallback(raw)
        return self._decode_simple(raw)

    def _decode_cmap(self, raw: bytes) -> str:
        assert self.cmap is not None
        out: list[str] = []
        step = self.cmap.code_len
        for i in range(0, len(raw) - step + 1, step):
            code = int.from_bytes(raw[i:i + step], "big")
            ch = self.cmap.map.get(code)
            if ch is None:
                self.unmapped += 1
            else:
                out.append(ch)
        return "".join(out)

    def _decode_identity_fallback(self, raw: bytes) -> str:
        # 无 ToUnicode 的 CID 字体：CID 通常不等于 Unicode，只能丢弃并计数
        self.unmapped += len(raw) // 2
        return ""

    def _decode_simple(self, raw: bytes) -> str:
        out = []
        for b in raw:
            if 0x20 <= b <= 0x7E or b in (0x09, 0x0A, 0x0D):
                out.append(chr(b))
            elif b in _WINANSI_EXTRA:
                out.append(_WINANSI_EXTRA[b])
            elif 0xA1 <= b <= 0xFF:
                out.append(chr(b))
            else:
                self.unmapped += 1
        return "".join(out)


# ---------------------------------------------------------------------------
# 内容流解释
# ---------------------------------------------------------------------------


@dataclass
class Run:
    text: str
    size: float
    y: float
    bold: bool


def _font_is_bold(font: dict, name: str) -> bool:
    base = str(font.get("BaseFont") or name or "")
    if re.search(r"Bold|Black|Heavy|Semibold|Demi", base, re.I):
        return True
    desc = font.get("FontDescriptor")
    if isinstance(desc, dict):
        try:
            if float(desc.get("StemV", 0) or 0) >= 120:
                return True
            if int(desc.get("Flags", 0) or 0) & 0x40000:
                return True
        except (TypeError, ValueError):
            pass
    return False


def extract_page_runs(page: dict, doc: PDFDoc) -> list[Run]:
    contents = doc.resolve(page.get("Contents"))
    chunks: list[bytes] = []
    if isinstance(contents, Stream):
        chunks.append(contents.decode())
    elif isinstance(contents, list):
        for item in contents:
            st = doc.resolve(item)
            if isinstance(st, Stream):
                chunks.append(st.decode())
    if not chunks:
        return []
    data = b"\n".join(chunks)
    resources = doc.resolve(page.get("Resources")) or {}
    fonts_dict = doc.resolve(resources.get("Font")) if isinstance(resources, dict) else None
    fonts: dict[str, FontDecoder] = {}

    def get_font(name: str) -> FontDecoder:
        if name not in fonts:
            fd = fonts_dict.get(name) if isinstance(fonts_dict, dict) else None
            fd = doc.resolve(fd)
            fonts[name] = FontDecoder(fd if isinstance(fd, dict) else {}, doc)
        return fonts[name]

    runs: list[Run] = []
    font_name = ""
    size = 10.0
    leading = 0.0
    tm_y = 0.0
    last_y: float | None = None
    buf: list[str] = []
    buf_size = size
    buf_bold = False
    buf_y = 0.0

    def flush() -> None:
        nonlocal buf, buf_y, buf_size, buf_bold
        if buf:
            runs.append(Run("".join(buf), buf_size, buf_y, buf_bold))
            buf = []

    def show(text: str) -> None:
        nonlocal buf_y, buf_size, buf_bold
        if not text:
            return
        if buf and abs(tm_y - buf_y) > 2.0:
            flush()
        if not buf:
            buf_y, buf_size = tm_y, size
            buf_bold = _font_is_bold(doc.resolve(fonts_dict.get(font_name)) if isinstance(fonts_dict, dict) and font_name in fonts_dict else {}, font_name)
        if abs(tm_y - buf_y) > 2.0:
            flush()
            buf_y = tm_y
        buf.append(text)

    pos = 0
    stack: list[Any] = []
    while pos < len(data):
        pos = _skip(data, pos)
        if pos >= len(data):
            break
        try:
            val, pos = parse_value(data, pos)
        except Exception:
            pos += 1
            continue
        if isinstance(val, tuple) and val and val[0] == "kw":
            op = val[1]
            if op == "BT":
                tm_y = 0.0
            elif op == "ET":
                flush()
            elif op == "Tf" and len(stack) >= 2:
                font_name = str(stack[-2])
                try:
                    size = float(stack[-1])
                except (TypeError, ValueError):
                    pass
            elif op in ("Td", "TD") and len(stack) >= 2:
                try:
                    ty = float(stack[-1])
                except (TypeError, ValueError):
                    ty = 0.0
                tm_y += ty
                if op == "TD":
                    leading = -ty
            elif op == "Tm" and len(stack) >= 6:
                try:
                    tm_y = float(stack[-1])
                except (TypeError, ValueError):
                    pass
            elif op == "TL" and stack:
                try:
                    leading = float(stack[-1])
                except (TypeError, ValueError):
                    pass
            elif op == "T*":
                tm_y -= leading or size * 1.2
            elif op == "Tj" and stack and isinstance(stack[-1], bytes):
                show(get_font(font_name).decode(stack[-1]))
            elif op == "TJ" and stack and isinstance(stack[-1], list):
                for item in stack[-1]:
                    if isinstance(item, bytes):
                        show(get_font(font_name).decode(item))
                    elif isinstance(item, (int, float)) and item < -2:
                        if buf:
                            buf.append(" ")
            elif op in ("'", '"') and stack and isinstance(stack[-1], bytes):
                tm_y -= leading or size * 1.2
                show(get_font(font_name).decode(stack[-1]))
            stack = []
            continue
        if isinstance(val, tuple):
            stack = []
            continue
        stack.append(val)
        if len(stack) > 32:
            stack = stack[-32:]
    flush()
    return [r for r in runs if r.text.strip()]


# ---------------------------------------------------------------------------
# 版面 → Section
# ---------------------------------------------------------------------------


def _join_lines(texts: list[str]) -> str:
    out = ""
    for t in texts:
        t = t.strip()
        if not t:
            continue
        if not out:
            out = t
        elif out[-1].isascii() and out[-1].isalnum() and t[0].isascii() and t[0].isalnum():
            out += " " + t
        else:
            out += t
    return out


_HEADING_NUM = re.compile(
    r"^\s*(?:"
    r"第[一二三四五六七八九十百零\d]{1,4}[章节篇部分]"
    r"|附录\s*[A-Z一二三四五六七八九十\d]{0,2}"
    r"|\d{1,2}(?:\.\d{1,2}){1,3}\s+\S.{0,50}"
    r"|\d{1,2}\s*[、.．]\s*\S.{0,50}"
    r"|[一二三四五六七八九十]{1,2}\s*[、.．]\s*\S.{0,50}"
    r")$"
)
_PAGE_NUM_LINE = re.compile(r"^\s*[-—–]?\s*\d{1,4}\s*[-—–/／]\s*\d{1,4}\s*[-—–]?\s*$")
_PAGE_MARKER = re.compile(r"^\s*[\[【(（]\s*(?:PAGE|第)\s*\d+\s*(?:页)?\s*[\]】)）]\s*$", re.I)
_LIST_ITEM = re.compile(r"^\s*(?:[-•·]\s+|\d{1,2}[.、)]\s*|[（(]\d{1,2}[)）])")
_SENTENCE_END = ("。", "；", "，", "：", "：", ",", ";", ":")


def _is_heading_line(text: str, size: float, body_size: float, bold: bool) -> bool:
    if not text or len(text) > 60:
        return False
    if text.endswith(_SENTENCE_END):
        return False
    if size >= body_size + 1.2:
        return True
    if bold and size >= body_size + 0.4 and len(text) <= 30:
        return True
    if _HEADING_NUM.match(text) and size >= body_size + 0.2 and len(text) <= 40:
        return True
    return False


def _join_para(parts: list[str]) -> str:
    out = ""
    for t in parts:
        t = t.strip()
        if not t:
            continue
        if not out:
            out = t
        elif out[-1].isascii() and out[-1].isalnum() and t[0].isascii() and t[0].isalnum():
            out += " " + t
        else:
            out += t
    return out


def parse_pdf(path: str) -> ParsedDocument:
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"PDF 超过 64MB 限制（{len(data) / 1024 / 1024:.1f}MB）")
    doc = PDFDoc(data)
    pages = doc.pages()
    if not pages:
        raise ValueError("PDF 未找到页面对象")
    per_page: list[list[Run]] = []
    for page in pages:
        per_page.append(extract_page_runs(page["page"], doc))
    sizes = Counter(round(r.size, 1) for runs in per_page for r in runs if r.size)
    body_size = sizes.most_common(1)[0][0] if sizes else 10.0
    sections: list[Section] = []
    current = Section(heading="", page_no=1, locator={"page": 1})
    paragraphs: list[str] = []
    page_count = len(pages)
    for page_no, runs in enumerate(per_page, 1):
        if not runs:
            continue
        # 同一页内按 y 聚合行
        lines: list[tuple[float, float, bool, str]] = []
        for r in runs:
            if lines and abs(r.y - lines[-1][0]) <= 2.0:
                y, s, bold, txt = lines[-1]
                lines[-1] = (y, max(s, r.size), bold or r.bold, txt + r.text)
            else:
                lines.append((r.y, r.size, r.bold, r.text))
        for y, sz, bold, raw in lines:
            text = raw.strip()
            if not text:
                continue
            if _PAGE_MARKER.match(text) or _PAGE_NUM_LINE.match(text):
                continue
            if _is_heading_line(text, sz, body_size, bold):
                if paragraphs:
                    current.blocks.append(Block(text=_join_para(paragraphs), page_no=page_no))
                    paragraphs = []
                sections.append(current)
                current = Section(heading=text, page_no=page_no, locator={"page": page_no})
            elif _LIST_ITEM.match(text):
                if paragraphs:
                    current.blocks.append(Block(text=_join_para(paragraphs), page_no=page_no))
                    paragraphs = []
                current.blocks.append(Block(text=text, page_no=page_no))
            else:
                paragraphs.append(text)
    if paragraphs:
        current.blocks.append(Block(text=_join_para(paragraphs), page_no=page_count))
    if current.blocks or current.heading:
        sections.append(current)
    sections = [s for s in sections if s.heading or s.blocks]
    warnings = list(doc.warnings)
    if doc.used_scan:
        warnings.append("xref 缺失/损坏，已回退为对象扫描")
    return ParsedDocument(
        doc_type="pdf",
        parser="pdf-native",
        sections=sections,
        page_count=page_count,
        warnings=warnings,
        metadata=doc.metadata(),
    )
