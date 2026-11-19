"""轻量图谱：实体/关系存储、邻居查询（对应 Neo4j 查询语义的 SQLite 实现）。"""
from __future__ import annotations

from collections import deque
from typing import Any

from .. import db


def get_entity(entity_id: str) -> dict[str, Any] | None:
    row = db.query_one("SELECT * FROM entity WHERE id=?", (entity_id,))
    if not row:
        return None
    row["props"] = db.loads(row.pop("props_json"), {})
    row["evidence_ids"] = db.loads(row.pop("evidence_ids_json"), [])
    return row


def list_entities(entity_type: str | None = None) -> list[dict[str, Any]]:
    if entity_type:
        rows = db.query("SELECT * FROM entity WHERE type=? ORDER BY name", (entity_type,))
    else:
        rows = db.query("SELECT * FROM entity ORDER BY type, name")
    for r in rows:
        r["props"] = db.loads(r.pop("props_json"), {})
        r["evidence_ids"] = db.loads(r.pop("evidence_ids_json"), [])
    return rows


def list_relations() -> list[dict[str, Any]]:
    rows = db.query("SELECT * FROM relation")
    for r in rows:
        r["props"] = db.loads(r.pop("props_json"), {})
        r["evidence_ids"] = db.loads(r.pop("evidence_ids_json"), [])
    return rows


def _adjacency() -> dict[str, list[dict[str, Any]]]:
    adj: dict[str, list[dict[str, Any]]] = {}
    for rel in db.query("SELECT * FROM relation"):
        adj.setdefault(rel["from_id"], []).append({"dir": "out", "rel": rel})
        adj.setdefault(rel["to_id"], []).append({"dir": "in", "rel": rel})
    return adj


def neighbors(equipment_id: str, hops: int = 2) -> dict[str, Any]:
    """从设备实体出发做 BFS，返回按跳数分层的节点、边与证据权重。"""
    adj = _adjacency()
    start = equipment_id
    if not adj.get(start):
        # 允许用 equipment.code / 其它入口
        row = db.query_one(
            "SELECT e.id FROM entity e WHERE e.name=? OR e.id=?",
            (equipment_id, equipment_id),
        )
        if row:
            start = row["id"]
    visited: dict[str, int] = {start: 0}
    queue: deque[str] = deque([start])
    edges: list[dict[str, Any]] = []
    seen_edges: set[str] = set()
    ev_weights: dict[str, float] = {}

    while queue:
        cur = queue.popleft()
        depth = visited[cur]
        if depth >= hops:
            continue
        for link in adj.get(cur, []):
            rel = link["rel"]
            other = rel["to_id"] if rel["from_id"] == cur else rel["from_id"]
            edge_id = rel["id"]
            if edge_id not in seen_edges:
                seen_edges.add(edge_id)
                edges.append({
                    "id": edge_id, "type": rel["type"],
                    "from": rel["from_id"], "to": rel["to_id"],
                    "evidence_ids": db.loads(rel["evidence_ids_json"], []),
                })
            for ev_id in db.loads(rel["evidence_ids_json"], []):
                ev_weights[ev_id] = max(ev_weights.get(ev_id, 0.0), 1.0 / (1 + depth))
            if other not in visited:
                visited[other] = depth + 1
                queue.append(other)
            elif visited[other] > depth + 1:
                visited[other] = depth + 1

    for node_id, depth in visited.items():
        ent = db.query_one("SELECT evidence_ids_json FROM entity WHERE id=?", (node_id,))
        if not ent:
            continue
        for ev_id in db.loads(ent["evidence_ids_json"], []):
            ev_weights[ev_id] = max(ev_weights.get(ev_id, 0.0), 1.0 / (1 + depth))

    return {"nodes": visited, "edges": edges, "evidence_weights": ev_weights}


def neighbor_evidence(equipment_id: str, hops: int = 2) -> dict[str, float]:
    return neighbors(equipment_id, hops=hops)["evidence_weights"]


def query_equipment_graph(equipment_id: str, max_hops: int = 2) -> dict[str, Any]:
    base = neighbors(equipment_id, hops=max_hops)
    node_ids = list(base["nodes"].keys())
    nodes = []
    if node_ids:
        marks = ",".join("?" for _ in node_ids)
        rows = db.query(f"SELECT * FROM entity WHERE id IN ({marks})", tuple(node_ids))
        by_id = {r["id"]: r for r in rows}
        for nid in node_ids:
            row = by_id.get(nid)
            if not row:
                continue
            nodes.append({
                "id": row["id"], "type": row["type"], "name": row["name"],
                "props": db.loads(row["props_json"], {}),
                "evidence_ids": db.loads(row["evidence_ids_json"], []),
                "hop": base["nodes"][nid],
            })
    return {"equipment_id": equipment_id, "max_hops": max_hops, "nodes": nodes, "edges": base["edges"]}


def neighbors_of_entity(entity_id: str, hops: int = 2) -> dict[str, Any]:
    return neighbors(entity_id, hops=hops)
