# 机维智链 MCP 工具服务（SSE 传输）。构建上下文为仓库根目录。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY mcp-server ./mcp-server

ENV MAINTGRAPH_API=http://knowledge-service:8000 \
    MCP_TRANSPORT=sse \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8765

EXPOSE 8765

CMD ["python", "-X", "utf8", "mcp-server/server.py"]
