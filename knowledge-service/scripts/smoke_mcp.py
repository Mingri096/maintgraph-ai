"""MCP 冒烟：以 stdio 客户端连接 mcp-server，检查 7 个工具与只读调用。

运行（须先启动 knowledge-service）：
    ../.venv/Scripts/python.exe -X utf8 scripts/smoke_mcp.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO = Path(__file__).resolve().parents[2]
SERVER = REPO / "mcp-server" / "server.py"
EXPECTED = {
    "get_equipment_profile", "search_manual_evidence", "search_repair_cases",
    "query_equipment_graph", "create_work_order_draft", "submit_repair_feedback",
    "propose_knowledge_update",
}


async def run() -> int:
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(SERVER)],
        env={**os.environ, "MAINTGRAPH_API": "http://127.0.0.1:8000", "PYTHONIOENCODING": "utf-8"},
    )
    fails: list[str] = []
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            print("[OK]" if names == EXPECTED else "[FAIL]", "tool list", sorted(names))
            if names != EXPECTED:
                fails.append(f"tools={sorted(names)}")

            profile = await session.call_tool("get_equipment_profile", {"equipment_id": "EQ-CK6150"})
            data = _data(profile)
            ok = isinstance(data, dict) and data.get("code") == "CK-6150"
            print("[OK]" if ok else "[FAIL]", "get_equipment_profile", data.get("name"))
            if not ok:
                fails.append("profile")

            search = await session.call_tool("search_manual_evidence", {
                "query": "主轴温升偏快 润滑脂 LG-2", "equipment_id": "EQ-CK6150", "top_k": 3})
            data = _data(search)
            results = (data or {}).get("results") or []
            ok = bool(results) and results[0].get("locator") and results[0].get("evidence_id")
            print("[OK]" if ok else "[FAIL]", "search_manual_evidence",
                  f"{len(results)} hits, locator={results[0].get('locator') if results else None}")
            if not ok:
                fails.append("search")

            cases = await session.call_tool("search_repair_cases", {"equipment_id": "EQ-CK6150"})
            data = _data(cases)
            ok = isinstance(data, dict) and len(data.get("cases") or []) >= 3
            print("[OK]" if ok else "[FAIL]", "search_repair_cases", (data or {}).get("total"))
            if not ok:
                fails.append("cases")

            graph = await session.call_tool("query_equipment_graph", {"equipment_id": "EQ-CK6150", "max_hops": 2})
            data = _data(graph)
            ok = isinstance(data, dict) and len(data.get("nodes") or []) >= 5
            print("[OK]" if ok else "[FAIL]", "query_equipment_graph",
                  f"nodes={len((data or {}).get('nodes') or [])} edges={len((data or {}).get('edges') or [])}")
            if not ok:
                fails.append("graph")

    print("\nFAILED:", fails if fails else "none")
    return 1 if fails else 0


def _data(result):
    if getattr(result, "structuredContent", None):
        return result.structuredContent
    for item in result.content or []:
        if getattr(item, "type", "") == "text":
            try:
                return json.loads(item.text)
            except json.JSONDecodeError:
                return item.text
    return None


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
