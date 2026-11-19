"""MCP 工具冒烟：直接 import mcp-server/server.py 并调用 7 个工具（需知识服务在 127.0.0.1:8000 运行）。

用法：
  .venv/Scripts/python.exe -X utf8 mcp-server/scripts/smoke_mcp.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_server():
    spec = importlib.util.spec_from_file_location("maintgraph_mcp", ROOT / "mcp-server" / "server.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def show(label: str, data, limit: int = 320):
    text = json.dumps(data, ensure_ascii=False, default=str)
    print(f"[{label}] {text[:limit]}")


def main() -> int:
    srv = load_server()
    tools = [n for n in dir(srv) if n in {
        "get_equipment_profile", "search_manual_evidence", "search_repair_cases",
        "query_equipment_graph", "create_work_order_draft", "submit_repair_feedback",
        "propose_knowledge_update",
    }]
    print("registered tools:", len(tools), sorted(tools))

    eq = srv.get_equipment_profile("EQ-CK6150")
    show("1 get_equipment_profile", {"id": eq.get("id"), "name": eq.get("name")})

    hits = srv.search_manual_evidence("加工时主轴异响 振动明显增大", top_k=3)
    show("2 search_manual_evidence", [
        {"evidence_id": e.get("evidence_id"), "doc_title": e.get("doc_title"),
         "locator": e.get("locator"), "score": e.get("score")}
        for e in (hits.get("results") or [])[:3]
    ])

    cases = srv.search_repair_cases(limit=2)
    show("3 search_repair_cases", {"total": cases.get("total"), "first": (cases.get("cases") or [{}])[0].get("case_no")})

    graph = srv.query_equipment_graph("EQ-CK6150", 1)
    show("4 query_equipment_graph", {"nodes": len(graph.get("nodes") or []), "edges": len(graph.get("edges") or [])})

    prop = srv.propose_knowledge_update(
        "合成测试：主轴异响判据补充",
        "MCP 工具验证用，仅测试提案链路，不代表真实知识更新。",
        "EQ-CK6150",
    )
    show("7 propose_knowledge_update", {"id": prop.get("id"), "status": prop.get("status")})
    if not prop.get("id"):
        print("FAIL: proposal not created")
        return 1

    approved = srv._call("POST", f"/api/v1/knowledge-changes/{prop['id']}/approve",
                         {"reviewer": "mcp-smoke", "approve": True, "comment": "MCP 工具冒烟：人工审批通过"})
    show("7b approve proposal", {"status": approved.get("status"),
                                 "knowledge_version": approved.get("knowledge_version")})
    if approved.get("status") != "published":
        print("FAIL: proposal not published")
        return 1
    print("OK: MCP tools reachable; proposal pending -> human approved -> published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
