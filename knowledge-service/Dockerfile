# 机维智链知识服务（FastAPI）。构建上下文为仓库根目录。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY knowledge-service/app ./app
COPY data ./data
COPY evaluation ./evaluation
COPY knowledge-service/scripts ./scripts

EXPOSE 8000
VOLUME ["/app/data"]

CMD ["sh", "-c", "python -X utf8 scripts/build_kb.py --reset && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
