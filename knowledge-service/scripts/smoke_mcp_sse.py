"""MCP 冒烟（SSE 传输，供 Nexent/远程客户端接入路径验证）。

前置：knowledge-service 在 8000，mcp-server 以 MCP_TRANSPORT=sse MCP_PORT=8765 运行。
    ../.venv/Scripts/python.exe -X utf8 scripts/smoke_mcp_sse.py
"""
from __future__ import annotations

import asyncio
import json
import sys

from mcp import ClientSession
from mcp.client.sse import sse_client

URL = "http://127.0.0.1:8765/sse"
EXPECTED = {
    "get_equipment_profile", "search_manual_evidence", "search_repair_cases",
    "query_equipment_graph", "create_work_order_draft", "submit_repair_feedback",
    "propose_knowledge_update",
}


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


async def run() -> int:
    fails: list[str] = []
    async with sse_client(URL) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {t.name for t in tools.tools}
            print("[OK]" if names == EXPECTED else "[FAIL]", "tool list", sorted(names))
            if names != EXPECTED:
                fails.append(f"tools={sorted(names)}")

            search = await session.call_tool("search_manual_evidence", {
                "query": "主轴温升偏快 润滑脂 LG-2", "equipment_id": "EQ-CK6150", "top_k": 3})
            data = _data(search)
            results = (data or {}).get("results") or []
            ok = bool(results) and results[0].get("evidence_id")
            print("[OK]" if ok else "[FAIL]", "search_manual_evidence",
                  f"{len(results)} hits locator={results[0].get('locator') if results else None}")
            if not ok:
                fails.append("search")

            graph = await session.call_tool("query_equipment_graph", {"equipment_id": "EQ-CK6150", "max_hops": 2})
            data = _data(graph)
            ok = isinstance(data, dict) and len(data.get("nodes") or []) >= 5
            print("[OK]" if ok else "[FAIL]", "query_equipment_graph",
                  f"nodes={len((data or {}).get('nodes') or [])}")
            if not ok:
                fails.append("graph")
    print("\nFAILED:", fails if fails else "none")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
