@echo off
set MCP_TRANSPORT=sse
set MCP_DISABLE_DNS_REBINDING=1
set MAINTGRAPH_API=http://127.0.0.1:8000
cd /d C:\\Users\\mingr\\Documents\\deepseek-harness\\default-workspace\\jvzhilian\\maintgraph-ai
".venv\Scripts\python.exe" mcp-server\server.py >> logs\mcp.log 2>> logs\mcp.err
