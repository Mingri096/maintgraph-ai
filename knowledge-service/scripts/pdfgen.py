"""零依赖 PDF 生成器（用于合成知识库语料）。

能力：
  * 读入 TrueType 字体（如 C:\\Windows\\Fonts\\simhei.ttf），按实际用到的字形做子集化；
  * Type0 / Identity-H 编码 + ToUnicode CMap，中文可复制、可被本项目的 PDF 解析器还原；
  * A4 版式、标题/正文/表格行、自动分页、页脚页码。

只用于生成演示语料，不是通用 PDF 库。
"""
from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# TrueType 字体解析与子集化
# ---------------------------------------------------------------------------

_MAGIC = 0xB1B0AFBA


class TrueTypeFont:
    def __init__(self, path: str) -> None:
        with open(path, "rb") as fh:
            self.data = fh.read()
        if self.data[:4] not in (b"\x00\x01\x00\x00", b"true", b"ttcf"):
            raise ValueError(f"不是 TrueType 字体: {path}")
        if self.data[:4] == b"ttcf":
            raise ValueError("不支持 ttc 字体集合，请传入 ttf")
        num_tables = struct.unpack(">H", self.data[4:6])[0]
        self.tables: dict[str, tuple[int, int]] = {}
        for i in range(num_tables):
            off = 12 + 16 * i
            tag = self.data[off:off + 4].decode("latin-1")
            t_off, t_len = struct.unpack(">II", self.data[off + 8:off + 16])
            self.tables[tag] = (t_off, t_len)
        head = self.tables["head"]
        self.units_per_em = struct.unpack(">H", self.data[head[0] + 18:head[0] + 20])[0]
        self.index_to_loc = struct.unpack(">h", self.data[head[0] + 50:head[0] + 52])[0]
        self.bbox = struct.unpack(">hhhh", self.data[head[0] + 36:head[0] + 44])
        maxp = self.tables["maxp"]
        self.num_glyphs = struct.unpack(">H", self.data[maxp[0] + 4:maxp[0] + 6])[0]
        hhea = self.tables["hhea"]
        self.num_hmetrics = struct.unpack(">H", self.data[hhea[0] + 34:hhea[0] + 36])[0]
        self.hmtx = self.tables["hmtx"]
        self.glyf = self.tables["glyf"]
        self.loca = self.tables["loca"]
        self.cmap = self._parse_cmap()
        self.family = self._parse_family()

    # -- 基础表 ---------------------------------------------------------
    def _parse_family(self) -> str:
        try:
            off, _ = self.tables["name"]
            fmt, count, string_off = struct.unpack(">HHH", self.data[off:off + 6])
            best = ""
            for i in range(count):
                rec = off + 6 + 12 * i
                pid, eid, lid, nid, length, so = struct.unpack(">HHHHHH", self.data[rec:rec + 12])
                if nid not in (1, 4, 6) or pid != 3 or lid not in (0x409, 0):
                    continue
                raw = self.data[off + string_off + so: off + string_off + so + length]
                try:
                    val = raw.decode("utf-16-be")
                except UnicodeDecodeError:
                    continue
                if nid == 1 and not best:
                    best = val
                elif nid == 6 and val and not best:
                    best = val
            return best or "SimHei"
        except Exception:
            return "SimHei"

    def _parse_cmap(self) -> dict[int, int]:
        off, _ = self.tables["cmap"]
        n = struct.unpack(">H", self.data[off + 2:off + 4])[0]
        subs = []
        for i in range(n):
            rec = off + 4 + 8 * i
            pid, eid, so = struct.unpack(">HHI", self.data[rec:rec + 8])
            subs.append((pid, eid, off + so))
        chosen = None
        for pid, eid, so in subs:
            if (pid, eid) == (3, 10):
                chosen = so
                break
        if chosen is None:
            for pid, eid, so in subs:
                if (pid, eid) in ((3, 1), (0, 3), (0, 4)):
                    chosen = so
                    break
        if chosen is None:
            return {}
        fmt = struct.unpack(">H", self.data[chosen:chosen + 2])[0]
        mapping: dict[int, int] = {}
        if fmt == 4:
            seg_count = struct.unpack(">H", self.data[chosen + 6:chosen + 8])[0] // 2
            end_off = chosen + 14
            start_off = end_off + seg_count * 2 + 2
            delta_off = start_off + seg_count * 2
            range_off = delta_off + seg_count * 2
            for s in range(seg_count):
                end = struct.unpack(">H", self.data[end_off + 2 * s:end_off + 2 * s + 2])[0]
                start = struct.unpack(">H", self.data[start_off + 2 * s:start_off + 2 * s + 2])[0]
                delta = struct.unpack(">h", self.data[delta_off + 2 * s:delta_off + 2 * s + 2])[0]
                ro = struct.unpack(">H", self.data[range_off + 2 * s:range_off + 2 * s + 2])[0]
                if start > end:
                    continue
                for code in range(start, min(end, 0xFFFF) + 1):
                    if ro == 0:
                        gid = (code + delta) & 0xFFFF
                    else:
                        addr = range_off + 2 * s + ro + 2 * (code - start)
                        gid = struct.unpack(">H", self.data[addr:addr + 2])[0]
                        if gid:
                            gid = (gid + delta) & 0xFFFF
                    if gid:
                        mapping[code] = gid
        elif fmt == 12:
            groups = struct.unpack(">I", self.data[chosen + 12:chosen + 16])[0]
            for g in range(groups):
                rec = chosen + 16 + 12 * g
                start, end, gid0 = struct.unpack(">III", self.data[rec:rec + 12])
                for code in range(start, end + 1):
                    mapping[code] = gid0 + (code - start)
        return mapping

    def glyph_offset(self, gid: int) -> tuple[int, int]:
        base = self.loca[0]
        if self.index_to_loc == 0:
            if gid >= self.num_glyphs:
                return 0, 0
            a = struct.unpack(">H", self.data[base + 2 * gid:base + 2 * gid + 2])[0] * 2
            b = struct.unpack(">H", self.data[base + 2 * gid + 2:base + 2 * gid + 4])[0] * 2
            return self.glyf[0] + a, self.glyf[0] + b
        a = struct.unpack(">I", self.data[base + 4 * gid:base + 4 * gid + 4])[0]
        b = struct.unpack(">I", self.data[base + 4 * gid + 4:base + 4 * gid + 8])[0]
        return self.glyf[0] + a, self.glyf[0] + b

    def advance(self, gid: int) -> int:
        if gid < self.num_hmetrics:
            off = self.hmtx[0] + 4 * gid
            return struct.unpack(">H", self.data[off:off + 2])[0]
        off = self.hmtx[0] + 4 * (self.num_hmetrics - 1)
        return struct.unpack(">H", self.data[off:off + 2])[0]

    def cmap_for_text(self, text: str) -> list[int]:
        out = []
        for ch in text:
            gid = self.cmap.get(ord(ch))
            if gid is None:
                gid = self.cmap.get(ord(ch), 0)
                if ch == " ":
                    gid = self.cmap.get(0x20, 0)
            out.append(gid or 0)
        return out

    # -- 子集化 ---------------------------------------------------------
    def _component_gids(self, gid: int) -> list[int]:
        try:
            s, e = self.glyph_offset(gid)
        except struct.error:
            return []
        if e <= s:
            return []
        raw = self.data[s:e]
        ncont = struct.unpack(">h", raw[:2])[0]
        if ncont >= 0:
            return []
        out, pos = [], 10
        while pos + 4 <= len(raw):
            flags, comp = struct.unpack(">HH", raw[pos:pos + 4])
            pos += 4
            out.append(comp)
            if flags & 0x0001:
                pos += 4
            else:
                pos += 2
            if flags & 0x0008:
                pos += 2
            elif flags & 0x0040:
                pos += 4
            elif flags & 0x0080:
                pos += 8
            if not flags & 0x0020:
                break
        return out

    def subset(self, gids: set[int]) -> "_SubsetFont":
        keep = {0}
        keep |= {g for g in gids if 0 < g < self.num_glyphs}
        frontier = list(keep)
        while frontier:
            gid = frontier.pop()
            for comp in self._component_gids(gid):
                if comp not in keep and comp < self.num_glyphs:
                    keep.add(comp)
                    frontier.append(comp)
        order = sorted(keep)
        old2new = {old: new for new, old in enumerate(order)}
        glyf = bytearray()
        loca = [0]
        for old in order:
            s, e = self.glyph_offset(old)
            if e <= s:
                loca.append(len(glyf))
                continue
            raw = bytearray(self.data[s:e])
            ncont = struct.unpack(">h", raw[:2])[0]
            if ncont < 0:
                pos = 10
                while pos + 4 <= len(raw):
                    flags, comp = struct.unpack(">HH", raw[pos:pos + 4])
                    new_comp = old2new.get(comp, 0)
                    raw[pos + 2:pos + 4] = struct.pack(">H", new_comp)
                    pos += 4
                    pos += 4 if flags & 0x0001 else 2
                    if flags & 0x0008:
                        pos += 2
                    elif flags & 0x0040:
                        pos += 4
                    elif flags & 0x0080:
                        pos += 8
                    if not flags & 0x0020:
                        break
            glyf.extend(raw)
            while len(glyf) % 4:
                glyf.append(0)
            loca.append(len(glyf))
        hmtx = bytearray()
        for i, old in enumerate(order):
            adv = self.advance(old)
            hmtx.extend(struct.pack(">Hh", adv, 0))
        tables: dict[str, bytes] = {}
        tables["glyf"] = bytes(glyf)
        tables["loca"] = b"".join(struct.pack(">I", v) for v in loca)
        tables["hmtx"] = bytes(hmtx)
        head = bytearray(self.data[self.tables["head"][0]:self.tables["head"][0] + self.tables["head"][1]])
        struct.pack_into(">h", head, 50, 1)  # long loca
        head[8:12] = b"\x00\x00\x00\x00"
        struct.pack_into(">I", head, 8, 0)
        tables["head"] = bytes(head)
        maxp = bytearray(self.data[self.tables["maxp"][0]:self.tables["maxp"][0] + self.tables["maxp"][1]])
        struct.pack_into(">H", maxp, 4, len(order))
        tables["maxp"] = bytes(maxp)
        hhea = bytearray(self.data[self.tables["hhea"][0]:self.tables["hhea"][0] + self.tables["hhea"][1]])
        struct.pack_into(">H", hhea, 34, len(order))
        tables["hhea"] = bytes(hhea)
        for tag in ("cvt ", "fpgm", "prep", "OS/2", "name", "cvt", "fpgm", "prep", "OS/2"):
            if tag in self.tables and tag not in tables:
                tables[tag] = self.data[self.tables[tag][0]:self.tables[tag][0] + self.tables[tag][1]]
        return _SubsetFont(self, tables, order, old2new, loca, glyf)


@dataclass
class _SubsetFont:
    original: TrueTypeFont
    tables: dict[str, bytes]
    gids: list[int]
    old2new: dict[int, int]
    loca: list[int]
    glyf: bytearray

    def to_bytes(self) -> bytes:
        tags = sorted(self.tables)
        n = len(tags)
        entry = 2 ** ((n - 1).bit_length() - 1) if n > 1 else 1
        search_range = entry * 16
        header = struct.pack(">IHHHH", 0x00010000, n, search_range, int(entry.bit_length() - 1), n * 16 - search_range)
        record_len = 16 * n
        offset = 12 + record_len
        records, bodies = [], []
        for tag in tags:
            payload = self.tables[tag]
            records.append((tag, _checksum(payload), offset, len(payload)))
            body = bytearray(payload)
            pad = (4 - len(body) % 4) % 4
            body.extend(b"\x00" * pad)
            bodies.append(bytes(body))
            offset += len(body)
        out = bytearray(header)
        for tag, chk, off, ln in records:
            out.extend(tag.encode("latin-1") + struct.pack(">III", chk, off, ln))
        for body in bodies:
            out.extend(body)
        # 修正 head.checkSumAdjustment
        head_off = next(off for tag, _, off, _ in records if tag == "head")
        adj = (_MAGIC - _checksum(bytes(out))) & 0xFFFFFFFF
        struct.pack_into(">I", out, head_off + 8, adj)
        return bytes(out)


def _checksum(data: bytes) -> int:
    total = 0
    for i in range(0, len(data) - len(data) % 4, 4):
        total = (total + struct.unpack(">I", data[i:i + 4])[0]) & 0xFFFFFFFF
    if len(data) % 4:
        rest = data[len(data) - len(data) % 4:] + b"\x00" * (4 - len(data) % 4)
        total = (total + struct.unpack(">I", rest)[0]) & 0xFFFFFFFF
    return total


# ---------------------------------------------------------------------------
# 页面布局与 PDF 输出
# ---------------------------------------------------------------------------


@dataclass
class Block:
    kind: str  # title | heading | subheading | body | table | note | small
    text: str = ""
    size: float = 0.0
    color: str = "black"
    indent: float = 0.0


@dataclass
class RenderedLine:
    text: str
    size: float
    x: float
    color: str
    indent: float = 0.0


SIZES = {"title": 22.0, "heading": 15.0, "subheading": 12.5, "body": 10.5,
         "table": 9.0, "small": 8.5, "note": 10.0}
COLORS = {"black": (0, 0, 0), "accent": (0.10, 0.25, 0.55), "gray": (0.35, 0.35, 0.35)}

PAGE_W, PAGE_H = 595.28, 841.89
MARGIN_L, MARGIN_R, MARGIN_T, MARGIN_B = 56.7, 56.7, 60.0, 60.0


class _PdfWriter:
    def __init__(self, font_path: str, title: str, meta: dict[str, str]) -> None:
        self.ttf = TrueTypeFont(font_path)
        self.title = title
        self.meta = meta
        self.objects: list[bytes] = []
        self.pages: list[tuple[bytes, bytes]] = []

    # -- 低层对象 -------------------------------------------------------
    def add(self, body: bytes) -> int:
        self.objects.append(body)
        return len(self.objects)

    def stream(self, data: bytes, extra: str = "") -> bytes:
        comp = zlib.compress(data)
        return b"<< /Length " + str(len(comp)).encode() + b" /Filter /FlateDecode " + extra.encode() + b" >>\nstream\n" + comp + b"\nendstream"

    # -- 字形与文本 -----------------------------------------------------
    def glyph_ids(self, text: str) -> list[int]:
        return self.ttf.cmap_for_text(text)

    def text_width(self, text: str, size: float) -> float:
        w = 0.0
        for ch in text:
            gid = self.ttf.cmap.get(ord(ch), 0)
            w += self.ttf.advance(gid) / self.ttf.units_per_em * size
        return w

    def wrap(self, text: str, size: float, width: float) -> list[str]:
        text = text.replace("\t", "    ")
        if not text:
            return [""]
        lines: list[str] = []
        cur = ""
        cur_w = 0.0
        for ch in text:
            cw = self.ttf.advance(self.ttf.cmap.get(ord(ch), 0)) / self.ttf.units_per_em * size
            if cur and cur_w + cw > width:
                lines.append(cur)
                cur, cur_w = ch, cw
            else:
                cur += ch
                cur_w += cw
        if cur:
            lines.append(cur)
        return lines

    @staticmethod
    def _remap_gids(content: bytes, old2new: dict[int, int]) -> bytes:
        def repl(m: re.Match) -> bytes:
            hexs = m.group(1).decode()
            out = "".join(f"{old2new.get(int(hexs[i:i + 4], 16), 0):04X}"
                          for i in range(0, len(hexs), 4))
            return b"<" + out.encode() + b">"
        return re.sub(rb"<([0-9A-F]+)>", repl, content)

    def hex_text(self, text: str) -> str:
        gids = self.glyph_ids(text)
        return "<" + "".join(f"{g:04X}" for g in gids) + ">"

    # -- 布局 -----------------------------------------------------------
    def render(self, blocks: list[Block]) -> None:
        lines: list[RenderedLine] = []
        usable = PAGE_W - MARGIN_L - MARGIN_R
        for b in blocks:
            if b.kind == "spacer":
                lines.append(RenderedLine("", 6.0, 0.0, "black"))
                continue
            if b.kind == "pagebreak":
                lines.append(RenderedLine("", -1.0, 0.0, "black"))
                continue
            size = b.size or SIZES.get(b.kind, 10.5)
            color = b.color or "black"
            width = usable - b.indent
            if b.kind in ("title", "heading", "subheading"):
                wrapped = self.wrap(b.text, size, width)
            elif b.kind == "table":
                wrapped = [b.text]
            else:
                wrapped = self.wrap(b.text, size, width)
            for w in wrapped:
                lines.append(RenderedLine(w, size, MARGIN_L + b.indent, color, b.indent))
        self._paginate(lines)

    def _paginate(self, lines: list[RenderedLine]) -> None:
        usable_h = PAGE_H - MARGIN_T - MARGIN_B
        pages: list[list[RenderedLine]] = [[]]
        y = 0.0
        for ln in lines:
            if ln.size < 0:
                if pages[-1]:
                    pages.append([])
                y = 0.0
                continue
            lead = ln.size * 1.55 if ln.text else ln.size * 0.6
            if ln.text and y + lead > usable_h - 10:
                pages.append([])
                y = 0.0
            pages[-1].append(ln)
            y += lead
        for idx, page_lines in enumerate(pages, 1):
            content = bytearray()
            y = PAGE_H - MARGIN_T
            for ln in page_lines:
                lead = ln.size * 1.55 if ln.text else ln.size * 0.6
                if ln.color != "black":
                    r, g, bl = COLORS.get(ln.color, (0, 0, 0))
                    content.extend(f"{r} {g} {bl} RG\n".encode())
                if ln.text:
                    content.extend(f"BT /F1 {ln.size} Tf 1 0 0 1 {ln.x:.2f} {y - ln.size * 0.8:.2f} Tm".encode())
                    content.extend(self.hex_text(ln.text).encode())
                    content.extend(b" Tj ET\n")
                y -= lead
            footer = f"{idx} / {len(pages)}"
            w = self.text_width(footer, 8.0)
            content.extend(f"BT /F1 8 Tf 0.4 0.4 0.4 rg 1 0 0 1 {(PAGE_W - w) / 2:.2f} {MARGIN_B - 20:.2f} Tm".encode())
            content.extend(self.hex_text(footer).encode())
            content.extend(b" Tj ET\n")
            self.pages.append((bytes(content), b""))

    # -- 序列化 ---------------------------------------------------------
    def save(self) -> bytes:
        if not self.pages:
            self.render([])
        used: set[int] = set()
        for content, _ in self.pages:
            for m in re.finditer(rb"<([0-9A-F]+)>", content):
                hexs = m.group(1).decode()
                for i in range(0, len(hexs), 4):
                    used.add(int(hexs[i:i + 4], 16))
        subset = self.ttf.subset(used)
        # 内容流里记录的是原字体 GID，嵌入子集后要改写成新 GID
        remapped: list[tuple[bytes, bytes]] = []
        for content, extra in self.pages:
            remapped.append((self._remap_gids(content, subset.old2new), extra))
        self.pages = remapped
        font_bytes = subset.to_bytes()
        cat = self.add(b"<< /Type /Catalog /Pages 2 0 R >>")
        pages_obj = self.add(b"<< /Type /Pages /Kids [] /Count 0 /MediaBox [0 0 595.28 841.89] >>")
        # 字体对象
        ff = self.add(self.stream(font_bytes, f"/Length1 {len(font_bytes)}"))
        scale = 1000.0 / self.ttf.units_per_em
        bbox = " ".join(str(int(round(v * scale))) for v in self.ttf.bbox)
        fd = self.add((
            f"<< /Type /FontDescriptor /FontName /F1 /Flags 4 /FontBBox [{bbox}] "
            f"/ItalicAngle 0 /Ascent 880 /Descent -120 "
            f"/CapHeight 700 /StemV 80 /FontFile2 {ff} 0 R >>"
        ).encode())
        w_array = " ".join(
            f"{subset.old2new[old]} [{int(round(self.ttf.advance(old) * 1000 / self.ttf.units_per_em))}]"
            for old in subset.gids if old in subset.old2new
        )
        cidfont = self.add((
            f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /F1 "
            f"/CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> "
            f"/FontDescriptor {fd} 0 R /DW 1000 /W [{w_array}] "
            f"/CIDToGIDMap /Identity >>"
        ).encode())
        cmap = self._to_unicode(subset)
        tu = self.add(self.stream(cmap))
        type0 = self.add((
            f"<< /Type /Font /Subtype /Type0 /BaseFont /F1 /Encoding /Identity-H "
            f"/DescendantFonts [{cidfont} 0 R] /ToUnicode {tu} 0 R >>"
        ).encode())
        # 页面对象
        kids = []
        for content, _ in self.pages:
            cs = self.add(self.stream(content))
            page = self.add((
                f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 595.28 841.89] "
                f"/Resources << /Font << /F1 {type0} 0 R >> >> /Contents {cs} 0 R >>"
            ).encode())
            kids.append(page)
        self.objects[pages_obj - 1] = (
            f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} "
            f"/MediaBox [0 0 595.28 841.89] >>"
        ).encode()
        info = self.add(
            b"<< /Title " + _pdf_str(self.title) + b" /Author " + _pdf_str(self.meta.get("author", ""))
            + b" /Subject " + _pdf_str(self.meta.get("subject", "")) + b" /Creator " + _pdf_str(self.meta.get("creator", "maintgraph-ai pdfgen")) + b" >>"
        )
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]
        for i, body in enumerate(self.objects, 1):
            offsets.append(len(out))
            out.extend(f"{i} 0 obj\n".encode())
            out.extend(body)
            out.extend(b"\nendobj\n")
        xref_at = len(out)
        out.extend(f"xref\n0 {len(self.objects) + 1}\n".encode())
        out.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            out.extend(f"{off:010d} 00000 n \n".encode())
        out.extend((
            f"trailer\n<< /Size {len(self.objects) + 1} /Root {cat} 0 R /Info {info} 0 R >>\n"
            f"startxref\n{xref_at}\n%%EOF\n"
        ).encode())
        return bytes(out)

    def _to_unicode(self, subset: _SubsetFont) -> bytes:
        pairs = []
        for old in subset.gids:
            new = subset.old2new[old]
            pairs.append((new, old))
        # 反查 unicode：遍历原字体 cmap
        rev: dict[int, int] = {}
        for code, gid in self.ttf.cmap.items():
            if gid not in rev:
                rev[gid] = code
        entries = []
        for new, old in pairs:
            code = rev.get(old)
            if code is None or code > 0xFFFF:
                continue
            entries.append(f"<{new:04X}> <{code:04X}>")
        lines = []
        for i in range(0, len(entries), 100):
            chunk = entries[i:i + 100]
            lines.append(f"{len(chunk)} beginbfchar")
            lines.extend(chunk)
            lines.append("endbfchar")
        body = (
            "/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n"
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
            "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n"
            "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
            + "\n".join(lines) + "\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend\n"
        ).encode()
        return body


def _utf16_hex(s: str) -> str:
    raw = s.encode("utf-16-be")
    return "<FEFF" + "".join("%02X" % byte for byte in raw) + ">"


def _pdf_str(s: str) -> bytes:
    # ASCII 用 (...) 字面量；非 ASCII 用 UTF-16BE 十六进制字符串（PDF 2.0 语义）
    if all(ord(ch) < 128 for ch in (s or "")):
        body = ""
        for ch in (s or ""):
            if ch in "()":
                body += "[" + ch + "]"
            elif ch == "[":
                body += "[]"
            else:
                body += ch
        return ("(" + body + ")").encode("latin-1")
    return _utf16_hex(s or "").encode("ascii")


def write_pdf(path: str, blocks: list[Block], title: str, meta: dict[str, str] | None = None,
              font_path: str | None = None) -> None:
    import os

    font_path = font_path or os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "simhei.ttf")
    writer = _PdfWriter(font_path, title, meta or {})
    writer.render(blocks)
    data = writer.save()
    with open(path, "wb") as fh:
        fh.write(data)


def plain_blocks(text: str, title: str | None = None) -> list[Block]:
    """把纯文本转成版式块：支持 markdown 标题、[PAGE n] 分页标记与编号标题。"""
    blocks: list[Block] = []
    if title:
        blocks.append(Block("title", title))
        blocks.append(Block("spacer"))
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("[page") and low.endswith("]"):
            blocks.append(Block("pagebreak"))
            continue
        m = re.match("^#+ +", line)
        if m:
            blocks.append(Block("heading", line[m.end():]))
            continue
        if (re.match("^(第[一二三四五六七八九十百零0-9]+[章节部篇]|附录)", line)
                or re.match("^[0-9]+([.][0-9]+)*[ 　][^ 　]", line)
                or re.match("^[一二三四五六七八九十][、.]", line)):
            blocks.append(Block("heading", line))
        else:
            blocks.append(Block("body", line))
    return blocks
