"""用官方 MCP SDK 通过公网地址连接 SSE，验证 7 个工具可列出、可调用（模拟 Nexent 侧）。"""
from __future__ import annotations

import asyncio
import sys

from mcp import ClientSession
from mcp.client.sse import sse_client

URL = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765/sse"


async def main() -> None:
    async with sse_client(URL, timeout=60) as (read, write):
        async with ClientSession(read, write) as session:
            init = await session.initialize()
            print(f"server: {init.serverInfo.name} {init.serverInfo.version}")
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            print(f"tools({len(names)}): {', '.join(names)}")
            r = await session.call_tool("kb_stats", {"refresh": False})
            data = r.structuredContent or {}
            print("kb_stats:", data.get("stats") or data)


if __name__ == "__main__":
    asyncio.run(main())
