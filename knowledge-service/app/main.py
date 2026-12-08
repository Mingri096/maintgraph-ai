"""机维智链 knowledge-service HTTP API（FastAPI）。

遵循设计说明书 11-2：统一信封 {code,message,request_id,data,page}。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import pathlib
import uuid
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import config, db
from .config import UPLOAD_DIR
from .services import evaluation, workorders
from .services.coverage import build_coverage
from .services.diagnosis import run_diagnosis
from .services.graph import query_equipment_graph
from .services.ingest import ingest_file, ingest_paths, now
from .services.retrieval import ensure_index, get_index, knowledge_version
from .services.llm import enabled as llm_enabled

app = FastAPI(title="机维智链 MaintGraph AI knowledge-service", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], allow_credentials=True,
    allow_methods=["*"], allow_headers=["*"],
)


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = f"REQ-{uuid.uuid4().hex[:12].upper()}"
    response = await call_next(request)
    response.headers["X-Request-Id"] = request.state.request_id
    return response


def envelope(request: Request, data: Any = None, page: dict | None = None) -> dict[str, Any]:
    return {
        "code": 0, "message": "ok",
        "request_id": getattr(request.state, "request_id", ""),
        "data": data, "page": page,
    }


@app.exception_handler(HTTPException)
async def http_exc_handler(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={
        "code": exc.status_code, "message": str(exc.detail),
        "request_id": getattr(request.state, "request_id", ""), "data": None, "page": None,
    })


@app.exception_handler(Exception)
async def generic_exc_handler(request: Request, exc: Exception):
    return JSONResponse(status_code=500, content={
        "code": 500, "message": f"{type(exc).__name__}: {exc}",
        "request_id": getattr(request.state, "request_id", ""), "data": None, "page": None,
    })


# ---------------- 模型 ----------------
class EquipmentIn(BaseModel):
    code: str
    name: str
    model: str | None = None
    manufacturer: str | None = None
    location: str | None = None


class SearchIn(BaseModel):
    query: str
    equipment_id: str | None = None
    top_k: int = Field(default=10, ge=1, le=50)


class DiagnosisIn(BaseModel):
    equipment_id: str
    symptom_text: str
    alarm_code: str | None = None
    measurements: dict[str, Any] = Field(default_factory=dict)
    operating_context: str | None = None
    operating_hours: str | None = None
    last_maintenance: str | None = None


class WorkOrderDraftIn(BaseModel):
    run_id: str
    rank: int = 1
    created_by: str = "agent"


class ApproveIn(BaseModel):
    approver: str = "maintenance.lead"


class FeedbackIn(BaseModel):
    work_order_id: str
    submitter: str
    confirmed_cause: str | None = None
    action_taken: str | None = None
    parts_used: list[str] = Field(default_factory=list)
    outcome: str | None = None
    duration_minutes: int | None = None
    symptom_original: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)


class ChangeReviewIn(BaseModel):
    reviewer: str
    approve: bool = True
    comment: str = ""


class ProposeIn(BaseModel):
    title: str
    summary: str = ""
    equipment_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    proposer: str = "agent"


class IngestPathsIn(BaseModel):
    equipment_id: str
    paths: list[str] = Field(min_length=1)
    version: str = "v1"


class AssetReviewIn(BaseModel):
    reviewer: str = "maintenance.lead"
    approve: bool = True
    note: str = ""


# ---------------- 基础 ----------------
@app.get("/api/v1/healthz")
def healthz(request: Request):
    return envelope(request, {"status": "ok", "time": now(), "llm_enabled": llm_enabled()})


@app.get("/api/v1/meta")
def meta(request: Request):
    return envelope(request, {
        "app": "机维智链 MaintGraph AI",
        "knowledge_version": knowledge_version(),
        "llm_enabled": llm_enabled(),
        "counts": {
            "equipment": db.query_one("SELECT COUNT(*) c FROM equipment")["c"],
            "documents": db.query_one("SELECT COUNT(*) c FROM asset_document")["c"],
            "chunks": db.query_one("SELECT COUNT(*) c FROM document_chunk")["c"],
            "cases": db.query_one("SELECT COUNT(*) c FROM repair_case")["c"],
            "entities": db.query_one("SELECT COUNT(*) c FROM entity")["c"],
            "relations": db.query_one("SELECT COUNT(*) c FROM relation")["c"],
            "diagnosis_runs": db.query_one("SELECT COUNT(*) c FROM diagnosis_run")["c"],
        },
    })


# ---------------- 设备 ----------------
@app.post("/api/v1/equipment")
def create_equipment(body: EquipmentIn, request: Request):
    exist = db.query_one("SELECT id FROM equipment WHERE code=?", (body.code,))
    if exist:
        raise HTTPException(409, f"设备编号已存在：{body.code}")
    eq_id = f"EQ-{uuid.uuid4().hex[:8].upper()}"
    db.insert("equipment", {
        "id": eq_id, "code": body.code, "name": body.name, "model": body.model,
        "manufacturer": body.manufacturer, "location": body.location,
        "status": "active", "props_json": "{}", "created_at": now(),
    })
    return envelope(request, get_equipment_row(eq_id))


def get_equipment_row(eq_id: str) -> dict[str, Any]:
    row = db.query_one("SELECT * FROM equipment WHERE id=? OR code=?", (eq_id, eq_id))
    if not row:
        raise HTTPException(404, f"设备不存在：{eq_id}")
    row["props"] = db.loads(row.pop("props_json"), {})
    return row


@app.get("/api/v1/equipment")
def list_equipment(request: Request):
    rows = db.query("SELECT * FROM equipment ORDER BY created_at")
    for r in rows:
        r["props"] = db.loads(r.pop("props_json"), {})
    return envelope(request, rows)


@app.get("/api/v1/equipment/{equipment_id}")
def equipment_detail(equipment_id: str, request: Request):
    return envelope(request, get_equipment_row(equipment_id))


# ---------------- 资产 ----------------
@app.post("/api/v1/assets/upload")
async def upload_asset(
    request: Request,
    equipment_id: str = Form(...),
    file: UploadFile = ...,
    title: str | None = Form(None),
):
    if not db.query_one("SELECT id FROM equipment WHERE id=? OR code=?", (equipment_id, equipment_id)):
        raise HTTPException(404, f"设备不存在：{equipment_id}")
    eq = db.query_one("SELECT id FROM equipment WHERE id=? OR code=?", (equipment_id, equipment_id))
    content = await file.read()
    if not content:
        raise HTTPException(400, "空文件")
    sha = hashlib.sha256(content).hexdigest()
    target_dir = UPLOAD_DIR / sha[:16]
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = pathlib.Path(file.filename or "upload.bin").name
    path = target_dir / safe_name
    path.write_bytes(content)
    try:
        result = ingest_file(eq["id"], path, title=title or pathlib.Path(safe_name).stem)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    result["filename"] = safe_name
    result["sha256"] = sha
    return envelope(request, result)


@app.get("/api/v1/assets")
def list_assets(request: Request, equipment_id: str | None = Query(None)):
    if equipment_id:
        rows = db.query(
            "SELECT * FROM asset_document WHERE equipment_id=? ORDER BY uploaded_at DESC",
            (equipment_id,),
        )
    else:
        rows = db.query("SELECT * FROM asset_document ORDER BY uploaded_at DESC")
    return envelope(request, rows)


@app.get("/api/v1/assets/{asset_id}/status")
def asset_status(asset_id: str, request: Request):
    doc = db.query_one("SELECT * FROM asset_document WHERE id=?", (asset_id,))
    if not doc:
        raise HTTPException(404, f"文档不存在：{asset_id}")
    chunks = db.query_one("SELECT COUNT(*) c FROM document_chunk WHERE document_id=?", (asset_id,))
    evidence = db.query_one("SELECT COUNT(*) c FROM evidence WHERE document_id=?", (asset_id,))
    return envelope(request, {
        "id": asset_id, "status": doc["status"], "chunks": chunks["c"],
        "evidence": evidence["c"], "title": doc["title"], "uploaded_at": doc["uploaded_at"],
    })


def _asset_row(asset_id: str) -> dict[str, Any]:
    doc = db.query_one("SELECT * FROM asset_document WHERE id=?", (asset_id,))
    if not doc:
        raise HTTPException(404, f"文档不存在：{asset_id}")
    doc["quality"] = db.loads(doc.pop("quality_json"), {})
    doc["parse_warnings"] = db.loads(doc.pop("parse_warnings_json"), [])
    doc["stale"] = bool(doc.get("stale"))
    doc["needs_review"] = bool(doc.get("needs_review"))
    doc.pop("sha256", None)
    return doc


@app.get("/api/v1/assets/{asset_id}")
def asset_detail(asset_id: str, request: Request):
    doc = _asset_row(asset_id)
    chunk_rows = db.query(
        "SELECT id, heading, page_no, locator_json, chunk_type, review_status, text "
        "FROM document_chunk WHERE document_id=? ORDER BY seq",
        (asset_id,),
    )
    chunks = []
    type_counts: dict[str, int] = {}
    for row in chunk_rows:
        locator = db.loads(row.pop("locator_json"), {})
        type_counts[row["chunk_type"]] = type_counts.get(row["chunk_type"], 0) + 1
        text = row.pop("text") or ""
        row["locator"] = locator
        row["preview"] = text[:300]
        chunks.append(row)
    ev = db.query_one("SELECT COUNT(*) c FROM evidence WHERE document_id=?", (asset_id,))
    return envelope(request, {
        **doc,
        "chunk_count": len(chunks),
        "chunk_types": type_counts,
        "evidence_count": ev["c"],
        "chunks": chunks,
    })


@app.get("/api/v1/assets/{asset_id}/chunks")
def asset_chunks(asset_id: str, request: Request):
    _asset_row(asset_id)
    rows = db.query(
        "SELECT id, seq, heading, page_no, locator_json, chunk_type, review_status, text "
        "FROM document_chunk WHERE document_id=? ORDER BY seq",
        (asset_id,),
    )
    for r in rows:
        r["locator"] = db.loads(r.pop("locator_json"), {})
    return envelope(request, rows)


@app.post("/api/v1/assets/{asset_id}/review")
def review_asset(asset_id: str, body: AssetReviewIn, request: Request):
    _asset_row(asset_id)
    decision = "approved" if body.approve else "rejected"
    with db.get_conn() as conn:
        conn.execute(
            "UPDATE asset_document SET needs_review=?, updated_at=? WHERE id=?",
            (0 if body.approve else 1, now(), asset_id),
        )
        conn.execute(
            "UPDATE document_chunk SET review_status=? WHERE document_id=?", (decision, asset_id)
        )
        conn.execute(
            "INSERT INTO audit_log (id,actor,action,target_type,target_id,payload_json,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                f"AUD-{uuid.uuid4().hex[:8].upper()}", body.reviewer,
                f"asset.review.{decision}", "asset_document", asset_id,
                db.dumps({"note": body.note}), now(),
            ),
        )
    return envelope(request, {"id": asset_id, "review_status": decision,
                              "needs_review": not body.approve,
                              "reviewer": body.reviewer, "note": body.note})


@app.post("/api/v1/assets/ingest")
def ingest_assets(body: IngestPathsIn, request: Request):
    eq = db.query_one("SELECT id FROM equipment WHERE id=? OR code=?", (body.equipment_id, body.equipment_id))
    if not eq:
        raise HTTPException(404, f"设备不存在：{body.equipment_id}")
    repo_root = pathlib.Path(__file__).resolve().parents[2]
    resolved: list[pathlib.Path] = []
    missing: list[str] = []
    for raw in body.paths:
        p = pathlib.Path(raw)
        candidates = [p] if p.is_absolute() else [repo_root / p, pathlib.Path.cwd() / p]
        hit = next((c for c in candidates if c.is_file()), None)
        if hit is None:
            missing.append(raw)
        else:
            resolved.append(hit.resolve())
    if missing:
        raise HTTPException(400, f"以下路径不存在：{missing}")
    return envelope(request, ingest_paths(eq["id"], resolved, version=body.version))


@app.get("/api/v1/ingest/jobs/{job_id}")
def ingest_job_detail(job_id: str, request: Request):
    row = db.query_one("SELECT * FROM ingest_job WHERE id=?", (job_id,))
    if not row:
        raise HTTPException(404, f"入库任务不存在：{job_id}")
    row["document_ids"] = db.loads(row.pop("document_ids_json"), [])
    row["errors"] = db.loads(row.pop("errors_json"), [])
    return envelope(request, row)


@app.post("/api/v1/assets/rebuild-index")
def rebuild_index(request: Request):
    ensure_index()
    chunks = db.query_one("SELECT COUNT(*) c FROM document_chunk")["c"]
    evidence = db.query_one("SELECT COUNT(*) c FROM evidence")["c"]
    return envelope(request, {"status": "rebuilt", "chunks": chunks,
                              "evidence": evidence, "knowledge_version": knowledge_version()})


# ---------------- 检索 / 图谱 / 案例 ----------------
@app.post("/api/v1/search")
def search(body: SearchIn, request: Request):
    results = get_index().search(body.query, body.equipment_id, top_k=body.top_k)
    ev_map = {
        e["chunk_id"]: e for e in db.query("SELECT * FROM evidence WHERE chunk_id IS NOT NULL")
    }
    for r in results:
        ev = ev_map.get(r["chunk_id"])
        r["evidence_id"] = ev["id"] if ev else None
        r["locator"] = ev["locator"] if ev else r.get("doc_title")
    return envelope(request, {"query": body.query, "results": results})


@app.get("/api/v1/cases")
def list_cases(request: Request, equipment_id: str | None = Query(None)):
    if equipment_id:
        rows = db.query("SELECT * FROM repair_case WHERE equipment_id=? ORDER BY occurred_at DESC", (equipment_id,))
    else:
        rows = db.query("SELECT * FROM repair_case ORDER BY occurred_at DESC")
    return envelope(request, rows)


@app.get("/api/v1/graph/equipment/{equipment_id}")
def graph_view(equipment_id: str, request: Request, max_hops: int = Query(2, ge=1, le=3)):
    try:
        return envelope(request, query_equipment_graph(equipment_id, max_hops))
    except Exception as exc:
        raise HTTPException(400, str(exc))


# ---------------- 知识覆盖度 ----------------
@app.get("/api/v1/knowledge/coverage")
def knowledge_coverage(request: Request, equipment_id: str | None = Query(None)):
    return envelope(request, build_coverage(equipment_id))


# ---------------- 诊断 ----------------
@app.post("/api/v1/diagnosis/runs")
def create_diagnosis(body: DiagnosisIn, request: Request):
    try:
        report = run_diagnosis(body.equipment_id, body.model_dump(exclude_none=True))
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return envelope(request, report)


@app.get("/api/v1/diagnosis/runs")
def list_diagnosis(request: Request):
    rows = db.query(
        "SELECT id, equipment_id, status, agent_version, knowledge_version, created_at "
        "FROM diagnosis_run ORDER BY created_at DESC"
    )
    return envelope(request, rows)


@app.get("/api/v1/diagnosis/runs/{run_id}")
def diagnosis_detail(run_id: str, request: Request):
    row = db.query_one("SELECT * FROM diagnosis_run WHERE id=?", (run_id,))
    if not row:
        raise HTTPException(404, f"诊断记录不存在：{run_id}")
    return envelope(request, db.loads(row["report_json"], {}))


# ---------------- 工单 / 反馈 / 知识变更 ----------------
@app.post("/api/v1/work-orders/drafts")
def draft_work_order(body: WorkOrderDraftIn, request: Request):
    try:
        return envelope(request, workorders.create_work_order_draft(body.run_id, body.rank, body.created_by))
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/v1/work-orders")
def list_work_orders(request: Request):
    return envelope(request, workorders.list_work_orders())


@app.get("/api/v1/work-orders/{order_id}")
def work_order_detail(order_id: str, request: Request):
    try:
        return envelope(request, workorders.get_work_order(order_id))
    except KeyError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/v1/work-orders/{order_id}/approve")
def approve_work_order(order_id: str, body: ApproveIn, request: Request):
    try:
        return envelope(request, workorders.approve_work_order(order_id, body.approver))
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/v1/repair-feedback")
def repair_feedback(body: FeedbackIn, request: Request):
    try:
        return envelope(request, workorders.submit_feedback(**body.model_dump()))
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/v1/knowledge-changes")
def list_changes(request: Request):
    return envelope(request, workorders.list_knowledge_changes())


@app.post("/api/v1/knowledge-changes")
def propose_change(body: ProposeIn, request: Request):
    try:
        return envelope(request, workorders.propose_knowledge_change(**body.model_dump()))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/v1/knowledge-changes/{change_id}/approve")
def approve_change(change_id: str, body: ChangeReviewIn, request: Request):
    try:
        return envelope(request, workorders.approve_knowledge_change(
            change_id, body.reviewer, body.approve, body.comment))
    except KeyError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))


# ---------------- 评测 ----------------
@app.post("/api/v1/evaluation/runs")
def create_evaluation(request: Request):
    return envelope(request, evaluation.run_evaluation())


@app.get("/api/v1/evaluation/runs")
def list_evaluations(request: Request):
    rows = db.query("SELECT id, dataset, status, created_at FROM evaluation_run ORDER BY created_at DESC")
    return envelope(request, rows)


@app.get("/api/v1/evaluation/runs/{eval_id}")
def evaluation_detail(eval_id: str, request: Request):
    row = db.query_one("SELECT * FROM evaluation_run WHERE id=?", (eval_id,))
    if not row:
        raise HTTPException(404, f"评测记录不存在：{eval_id}")
    return envelope(request, {"id": row["id"], "dataset": row["dataset"],
                              "status": row["status"], "created_at": row["created_at"],
                              "metrics": db.loads(row["metrics_json"], {})})


@app.on_event("startup")
def startup():
    db.init_db()
    from . import seed
    seed.ensure_seed()
    ensure_index()
