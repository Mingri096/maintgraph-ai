"""四通道检索：BM25(FTS5) / 字符 n-gram 向量 / 维修案例 / 图谱邻居。

融合公式按设计说明书 8.2：
S = 0.40*norm(vec) + 0.25*norm(bm25) + 0.20*norm(case) + 0.15*norm(graph) - 0.10*stale
"""
from __future__ import annotations

import math
import threading
from collections import Counter
from typing import Any

from .. import db
from ..config import KNOWLEDGE_VERSION
from ..textutil import cosine, fts_query, term_vector, tokenize

W_VEC, W_BM25, W_CASE, W_GRAPH, W_STALE = 0.40, 0.25, 0.20, 0.15, 0.10


class ChunkRecord:
    __slots__ = ("id", "document_id", "seq", "heading", "page_no", "text",
                 "doc_title", "stale", "tf")

    def __init__(self, row: dict[str, Any], doc_title: str, stale: int):
        self.id = row["id"]
        self.document_id = row["document_id"]
        self.seq = row["seq"]
        self.heading = row.get("heading") or ""
        self.page_no = row.get("page_no")
        self.text = row["text"]
        self.doc_title = doc_title
        self.stale = stale
        self.tf = term_vector(row["text"])


class RetrievalIndex:
    def __init__(self) -> None:
        self.chunks: list[ChunkRecord] = []
        self.by_id: dict[str, ChunkRecord] = {}
        self.doc_titles: dict[str, str] = {}
        self.idf: dict[str, float] = {}
        self.case_tf: dict[str, tuple[Counter, dict]] = {}
        self.ready = False
        self._lock = threading.Lock()

    # ---------- 构建 ----------
    def rebuild(self) -> None:
        with self._lock:
            rows = db.query("SELECT * FROM document_chunk ORDER BY document_id, seq")
            docs = db.query("SELECT id, title, stale FROM asset_document")
            self.doc_titles = {d["id"]: d["title"] for d in docs}
            stale_map = {d["id"]: d["stale"] for d in docs}
            self.chunks = [
                ChunkRecord(r, self.doc_titles.get(r["document_id"], ""), stale_map.get(r["document_id"], 0))
                for r in rows
            ]
            self.by_id = {c.id: c for c in self.chunks}

            df: Counter = Counter()
            for c in self.chunks:
                df.update(set(c.tf.keys()))
            n = max(len(self.chunks), 1)
            self.idf = {t: math.log((n + 1) / (dfi + 1)) + 1.0 for t, dfi in df.items()}

            # FTS5：CJK bigram 预分词
            with db.get_conn() as conn:
                conn.execute("DELETE FROM chunk_fts")
                conn.executemany(
                    "INSERT INTO chunk_fts (chunk_id, tokens) VALUES (?, ?)",
                    [(c.id, " ".join(tokenize(c.text))) for c in self.chunks],
                )

            self.case_tf = {}
            for case in db.query("SELECT * FROM repair_case"):
                text = " ".join(filter(None, [
                    case.get("symptom_original"), case.get("confirmed_cause"),
                    case.get("action_taken"), case.get("operating_context"),
                ]))
                self.case_tf[case["id"]] = (term_vector(text), case)
            self.ready = True

    # ---------- 通道 ----------
    def bm25_scores(self, text: str, limit: int = 40) -> dict[str, float]:
        q = fts_query(text)
        if not q:
            return {}
        try:
            rows = db.query(
                "SELECT chunk_id, -bm25(chunk_fts) AS s FROM chunk_fts "
                "WHERE chunk_fts MATCH ? ORDER BY s DESC LIMIT ?",
                (q, limit),
            )
        except Exception:
            return {}
        return {r["chunk_id"]: float(r["s"]) for r in rows}

    def vector_scores(self, text: str, limit: int = 40) -> dict[str, float]:
        qvec = term_vector(text)
        if not qvec:
            return {}
        scored = []
        for c in self.chunks:
            score = cosine(qvec, c.tf, self.idf)
            if score > 0:
                scored.append((c.id, score))
        scored.sort(key=lambda x: x[1], reverse=True)
        return dict(scored[:limit])

    def case_scores(self, text: str, equipment_id: str | None = None, limit: int = 10) -> dict[str, float]:
        qvec = term_vector(text)
        if not qvec:
            return {}
        scored = []
        for case_id, (tf, case) in self.case_tf.items():
            if equipment_id and case.get("equipment_id") not in (equipment_id, None):
                continue
            score = cosine(qvec, tf, self.idf)
            if score > 0:
                scored.append((case_id, score))
        scored.sort(key=lambda x: x[1], reverse=True)
        return dict(scored[:limit])

    def case_chunk_scores(self, case_scored: dict[str, float]) -> dict[str, float]:
        """案例证据引用映射到 chunk。"""
        out: dict[str, float] = {}
        if not case_scored:
            return out
        cases = db.query("SELECT id, evidence_refs_json FROM repair_case")
        ref_map = {c["id"]: db.loads(c["evidence_refs_json"], []) for c in cases}
        for case_id, score in case_scored.items():
            for chunk_id in ref_map.get(case_id, []):
                if chunk_id in self.by_id:
                    out[chunk_id] = max(out.get(chunk_id, 0.0), score)
        return out

    # ---------- 融合 ----------
    def search(self, text: str, equipment_id: str | None = None, top_k: int = 50) -> list[dict[str, Any]]:
        if not self.ready:
            self.rebuild()
        bm25 = self.bm25_scores(text)
        vec = self.vector_scores(text)
        cases = self.case_scores(text, equipment_id)
        case_chunks = self.case_chunk_scores(cases)
        graph = graph_chunk_scores(equipment_id) if equipment_id else {}

        def norm(d: dict[str, float]) -> dict[str, float]:
            if not d:
                return {}
            m = max(d.values())
            return {k: v / m for k, v in d.items()} if m > 0 else d

        bm25_n, vec_n, case_n, graph_n = norm(bm25), norm(vec), norm(case_chunks), norm(graph)

        fused: dict[str, dict[str, float]] = {}
        for name, channel, weight in (
            ("bm25", bm25_n, W_BM25), ("vector", vec_n, W_VEC),
            ("case", case_n, W_CASE), ("graph", graph_n, W_GRAPH),
        ):
            for cid, s in channel.items():
                if cid not in self.by_id:
                    continue
                item = fused.setdefault(cid, {"bm25": 0.0, "vector": 0.0, "case": 0.0, "graph": 0.0})
                item[name] = s
                item["fused"] = item.get("fused", 0.0) + weight * s

        results: list[dict[str, Any]] = []
        for cid, parts in fused.items():
            c = self.by_id[cid]
            stale = W_STALE if c.stale else 0.0
            score = parts.get("fused", 0.0) - stale
            results.append({
                "chunk_id": cid,
                "document_id": c.document_id,
                "doc_title": c.doc_title,
                "heading": c.heading,
                "page_no": c.page_no,
                "text": c.text,
                "scores": {
                    "bm25": round(parts.get("bm25", 0.0), 4),
                    "vector": round(parts.get("vector", 0.0), 4),
                    "case": round(parts.get("case", 0.0), 4),
                    "graph": round(parts.get("graph", 0.0), 4),
                    "fused": round(score, 4),
                },
                "stale": bool(c.stale),
            })
        results.sort(key=lambda x: x["scores"]["fused"], reverse=True)
        return results[:top_k]

    def search_cases(self, text: str, equipment_id: str | None = None, top_k: int = 10) -> list[dict[str, Any]]:
        if not self.ready:
            self.rebuild()
        scored = self.case_scores(text, equipment_id, top_k)
        out = []
        for case_id, score in scored.items():
            case = self.case_tf[case_id][1]
            out.append({
                "case_id": case_id,
                "case_no": case["case_no"],
                "symptom": case["symptom_original"],
                "confirmed_cause": case.get("confirmed_cause"),
                "action": case.get("action_taken"),
                "synthetic": bool(case.get("synthetic")),
                "score": round(score, 4),
            })
        return out


_index: RetrievalIndex | None = None


def get_index() -> RetrievalIndex:
    global _index
    if _index is None:
        _index = RetrievalIndex()
        _index.rebuild()
    return _index


def graph_chunk_scores(equipment_id: str, hops: int = 2) -> dict[str, float]:
    from .graph import neighbor_evidence  # 延迟导入避免环
    ev_weights = neighbor_evidence(equipment_id, hops=hops)
    if not ev_weights:
        return {}
    rows = db.query("SELECT id, chunk_id FROM evidence WHERE chunk_id IS NOT NULL")
    out: dict[str, float] = {}
    for row in rows:
        w = ev_weights.get(row["id"])
        if w:
            out[row["chunk_id"]] = max(out.get(row["chunk_id"], 0.0), w)
    return out


def evidence_rows_for_chunks(chunk_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not chunk_ids:
        return {}
    marks = ",".join("?" for _ in chunk_ids)
    rows = db.query(f"SELECT * FROM evidence WHERE chunk_id IN ({marks})", tuple(chunk_ids))
    return {r["chunk_id"]: r for r in rows}


def ensure_index() -> None:
    global _index
    if _index is None:
        _index = RetrievalIndex()
    _index.rebuild()


def knowledge_version() -> str:
    row = db.query_one("SELECT version FROM knowledge_version ORDER BY created_at DESC LIMIT 1")
    return row["version"] if row else KNOWLEDGE_VERSION
