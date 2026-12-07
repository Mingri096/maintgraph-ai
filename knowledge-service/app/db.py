"""SQLite 存储层与表结构（对应设计说明书 11-1 的业务表）。"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from typing import Any, Iterator

from .config import DATA_DIR, DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS sys_user (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS equipment (
  id TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
  model TEXT, manufacturer TEXT, location TEXT, status TEXT NOT NULL DEFAULT 'active',
  props_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS asset_document (
  id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, title TEXT NOT NULL,
  filename TEXT, doc_type TEXT NOT NULL, version TEXT NOT NULL DEFAULT 'v1',
  status TEXT NOT NULL DEFAULT 'indexed', sha256 TEXT, page_count INTEGER,
  stale INTEGER NOT NULL DEFAULT 0, uploaded_at TEXT NOT NULL,
  parser TEXT, parse_warnings_json TEXT NOT NULL DEFAULT '[]',
  quality_json TEXT NOT NULL DEFAULT '{}', needs_review INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS document_chunk (
  id TEXT PRIMARY KEY, document_id TEXT NOT NULL, seq INTEGER NOT NULL,
  heading TEXT, page_no INTEGER, text TEXT NOT NULL,
  char_start INTEGER NOT NULL DEFAULT 0, char_end INTEGER NOT NULL DEFAULT 0,
  locator_json TEXT NOT NULL DEFAULT '{}', chunk_type TEXT NOT NULL DEFAULT 'text',
  review_status TEXT NOT NULL DEFAULT 'auto'
);
CREATE TABLE IF NOT EXISTS evidence (
  id TEXT PRIMARY KEY, source_type TEXT NOT NULL, source_id TEXT NOT NULL,
  document_id TEXT, chunk_id TEXT, case_id TEXT, locator TEXT NOT NULL,
  snippet TEXT NOT NULL, confidence REAL NOT NULL DEFAULT 0.8, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repair_case (
  id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, case_no TEXT UNIQUE NOT NULL,
  occurred_at TEXT, symptom_original TEXT NOT NULL, alarm_code TEXT,
  operating_context TEXT, measurements_json TEXT NOT NULL DEFAULT '{}',
  inspection_steps_json TEXT NOT NULL DEFAULT '[]', confirmed_cause TEXT,
  action_taken TEXT, parts_used_json TEXT NOT NULL DEFAULT '[]',
  outcome TEXT, duration_minutes INTEGER, evidence_refs_json TEXT NOT NULL DEFAULT '[]',
  reviewer_status TEXT NOT NULL DEFAULT 'approved', synthetic INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS entity (
  id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
  props_json TEXT NOT NULL DEFAULT '{}', evidence_ids_json TEXT NOT NULL DEFAULT '[]',
  version TEXT NOT NULL DEFAULT 'kv-0.1.0', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS relation (
  id TEXT PRIMARY KEY, type TEXT NOT NULL, from_id TEXT NOT NULL, to_id TEXT NOT NULL,
  props_json TEXT NOT NULL DEFAULT '{}', evidence_ids_json TEXT NOT NULL DEFAULT '[]',
  version TEXT NOT NULL DEFAULT 'kv-0.1.0', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diagnosis_run (
  id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, input_json TEXT NOT NULL,
  status TEXT NOT NULL, report_json TEXT NOT NULL, agent_version TEXT NOT NULL,
  knowledge_version TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS diagnosis_candidate (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, rank INTEGER NOT NULL,
  fault_mode TEXT NOT NULL, score REAL NOT NULL, report_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS work_order (
  id TEXT PRIMARY KEY, code TEXT UNIQUE NOT NULL, equipment_id TEXT NOT NULL,
  run_id TEXT, candidate_rank INTEGER, title TEXT NOT NULL, description TEXT,
  parts_json TEXT NOT NULL DEFAULT '[]', tools_json TEXT NOT NULL DEFAULT '[]',
  safety TEXT NOT NULL DEFAULT 'medium', status TEXT NOT NULL DEFAULT 'draft',
  created_by TEXT NOT NULL DEFAULT 'agent', approved_by TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS repair_feedback (
  id TEXT PRIMARY KEY, work_order_id TEXT NOT NULL, submitter TEXT NOT NULL,
  symptom_original TEXT, confirmed_cause TEXT, action_taken TEXT,
  parts_used_json TEXT NOT NULL DEFAULT '[]', outcome TEXT, duration_minutes INTEGER,
  evidence_refs_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge_change (
  id TEXT PRIMARY KEY, change_type TEXT NOT NULL, target_type TEXT NOT NULL,
  target_id TEXT NOT NULL, payload_json TEXT NOT NULL,
  source_feedback_id TEXT, status TEXT NOT NULL DEFAULT 'pending',
  reviewer TEXT, comment TEXT, rollback_point TEXT, created_at TEXT NOT NULL,
  published_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
  id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
  target_type TEXT NOT NULL, target_id TEXT NOT NULL,
  payload_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS evaluation_run (
  id TEXT PRIMARY KEY, dataset TEXT NOT NULL, status TEXT NOT NULL,
  metrics_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tool_call_log (
  id TEXT PRIMARY KEY, tool TEXT NOT NULL, args_json TEXT NOT NULL DEFAULT '{}',
  result_summary TEXT, ok INTEGER NOT NULL DEFAULT 1, latency_ms INTEGER,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge_version (
  id TEXT PRIMARY KEY, version TEXT UNIQUE NOT NULL, changelog TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ingest_job (
  id TEXT PRIMARY KEY, equipment_id TEXT, status TEXT NOT NULL DEFAULT 'running',
  total INTEGER NOT NULL DEFAULT 0, processed INTEGER NOT NULL DEFAULT 0,
  failed INTEGER NOT NULL DEFAULT 0, document_ids_json TEXT NOT NULL DEFAULT '[]',
  errors_json TEXT NOT NULL DEFAULT '[]', created_at TEXT NOT NULL, finished_at TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
  chunk_id UNINDEXED, tokens
);
CREATE INDEX IF NOT EXISTS idx_chunk_doc ON document_chunk(document_id);
CREATE INDEX IF NOT EXISTS idx_evidence_chunk ON evidence(chunk_id);
CREATE INDEX IF NOT EXISTS idx_relation_from ON relation(from_id);
CREATE INDEX IF NOT EXISTS idx_relation_to ON relation(to_id);
"""

_lock = threading.Lock()
_initialized = False


def _connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """旧库增量迁移：新增列 / 新表（幂等）。"""
    additions = {
        "asset_document": [
            ("parser", "TEXT"),
            ("parse_warnings_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("quality_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("needs_review", "INTEGER NOT NULL DEFAULT 0"),
            ("updated_at", "TEXT"),
        ],
        "document_chunk": [
            ("locator_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("chunk_type", "TEXT NOT NULL DEFAULT 'text'"),
            ("review_status", "TEXT NOT NULL DEFAULT 'auto'"),
        ],
    }
    for table, cols in additions.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for name, ddl in cols:
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def init_db() -> None:
    global _initialized
    with _lock:
        if _initialized:
            return
        conn = _connect()
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
        conn.close()
        _initialized = True


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    init_db()
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def query(sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params: tuple = ()) -> dict[str, Any] | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> None:
    with get_conn() as conn:
        conn.execute(sql, params)


def insert(table: str, data: dict[str, Any]) -> None:
    cols = ", ".join(data.keys())
    marks = ", ".join("?" for _ in data)
    execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", tuple(data.values()))


def upsert(table: str, data: dict[str, Any], conflict: str = "id") -> None:
    cols = ", ".join(data.keys())
    marks = ", ".join("?" for _ in data)
    updates = ", ".join(f"{k}=excluded.{k}" for k in data if k != conflict)
    execute(
        f"INSERT INTO {table} ({cols}) VALUES ({marks}) "
        f"ON CONFLICT({conflict}) DO UPDATE SET {updates}",
        tuple(data.values()),
    )


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(text: str | None, default: Any = None) -> Any:
    if not text:
        return default
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return default
