"""构建演示知识库：重置数据库 → 写入设备/案例/本体种子 → 批量入库多模态演示文档。

用法：
    ../.venv/Scripts/python.exe -X utf8 scripts/build_kb.py            # 保留现有库，仅增量入库
    ../.venv/Scripts/python.exe -X utf8 scripts/build_kb.py --reset    # 删除当前 SQLite 库后全量重建
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

from app import db  # noqa: E402
from app.config import DB_PATH  # noqa: E402
from app.seed import ensure_seed  # noqa: E402
from app.services.ingest import ingest_paths  # noqa: E402

DEMO_DOCS = ROOT / "data" / "synthetic" / "docs"


def reset_db() -> None:
    for suffix in ("", "-wal", "-shm"):
        path = Path(str(DB_PATH) + suffix)
        if path.exists():
            path.unlink()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="删除现有 SQLite 库后全量重建")
    args = parser.parse_args()
    if args.reset:
        reset_db()
    db.init_db()
    ensure_seed()

    if not DEMO_DOCS.exists():
        raise SystemExit(f"缺少演示文档目录 {DEMO_DOCS}，请先运行 scripts/make_demo_docs.py")
    paths = [p for p in sorted(DEMO_DOCS.iterdir()) if p.is_file()]
    result = ingest_paths("EQ-CK6150", paths, version="v1")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    docs = db.query(
        "SELECT id,title,doc_type,parser,status,page_count,needs_review,quality_json "
        "FROM asset_document WHERE stale=0 ORDER BY uploaded_at"
    )
    print(f"\n知识库共 {len(docs)} 个有效文档：")
    for row in docs:
        quality = json.loads(row["quality_json"] or "{}")
        print(
            f"  {row['id']}  {row['title'][:24]:26} {row['parser'] or '-':12} "
            f"{row['status']:13} pages={row['page_count']} chunks={quality.get('chunk_count')} "
            f"coverage={quality.get('coverage')}"
        )


if __name__ == "__main__":
    main()
