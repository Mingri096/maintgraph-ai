"""中文/英文混合文本的离线分词与向量工具（零第三方依赖）。

分词策略：ASCII 词按词切分；连续 CJK 字符按字符 bigram 切分（单字时保留单字）。
这样 SQLite FTS5 的默认 unicode61 分词器也能正确检索中文。
"""
from __future__ import annotations

import math
import re
from collections import Counter
from typing import Iterable

_CJK = r"\u3400-\u4dbf\u4e00-\u9fff"
_TOKEN_RE = re.compile(rf"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*|[{_CJK}]+")

STOPWORDS = {
    "的", "了", "是", "在", "和", "与", "及", "或", "有", "无", "为", "对",
    "上", "下", "中", "内", "外", "时", "后", "前", "并", "也", "都", "而",
    "the", "a", "an", "of", "to", "and", "or", "in", "on", "for", "is", "are",
}


def normalize(text: str) -> str:
    text = (text or "").replace("\u3000", " ").replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def tokenize(text: str) -> list[str]:
    """返回检索 token（小写；CJK bigram；保留 ASCII 词）。"""
    text = normalize(text).lower()
    tokens: list[str] = []
    for m in _TOKEN_RE.finditer(text):
        piece = m.group(0)
        if re.fullmatch(rf"[{_CJK}]+", piece):
            if len(piece) == 1:
                tokens.append(piece)
            else:
                tokens.extend(piece[i:i + 2] for i in range(len(piece) - 1))
        else:
            tokens.append(piece)
    return [t for t in tokens if t not in STOPWORDS]


def bigrams_only(text: str) -> list[str]:
    return tokenize(text)


def fts_query(text: str) -> str:
    """构造 FTS5 OR 查询。"""
    toks = []
    seen = set()
    for t in tokenize(text):
        if t not in seen:
            seen.add(t)
            toks.append(t)
    escaped = [f'"{t}"' for t in toks]
    return " OR ".join(escaped)


def term_vector(text: str) -> Counter:
    return Counter(tokenize(text))


def cosine(a: Counter, b: Counter, idf: dict[str, float] | None = None) -> float:
    if not a or not b:
        return 0.0
    common = set(a) & set(b)
    if not common:
        return 0.0
    if idf:
        num = sum(a[t] * b[t] * idf.get(t, 1.0) ** 2 for t in common)
        na = math.sqrt(sum((v * idf.get(t, 1.0)) ** 2 for t, v in a.items()))
        nb = math.sqrt(sum((v * idf.get(t, 1.0)) ** 2 for t, v in b.items()))
    else:
        num = sum(a[t] * b[t] for t in common)
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0 or nb == 0:
        return 0.0
    return num / (na * nb)


def jaccard_similarity(a: str, b: str) -> float:
    sa, sb = set(tokenize(a)), set(tokenize(b))
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def split_paragraphs(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    return parts or [text.strip()]


def chunk_text(paragraphs: Iterable[str], max_chars: int = 520, overlap: int = 80) -> list[str]:
    """把段落合并成 ~max_chars 的块，块间保留 overlap 字符。"""
    chunks: list[str] = []
    buf = ""
    for para in paragraphs:
        para = normalize(para)
        if not para:
            continue
        if buf and len(buf) + len(para) + 1 > max_chars:
            chunks.append(buf)
            buf = buf[-overlap:] if overlap else ""
            if buf:
                buf += " "
            buf += para
        else:
            buf = f"{buf} {para}".strip() if buf else para
    if buf:
        chunks.append(buf)
    return chunks
