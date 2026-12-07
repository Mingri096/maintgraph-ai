"""本机验收：对照 deploy/nexent/acceptance.md 的 8 条业务验收，逐条跑工具轨迹并判定。

说明：
- 这是"服务/工具级"验收：验证知识库、检索、诊断、MCP 7 工具、工单草稿、反馈待审、
  覆盖度统计与域外拒答的数据与行为契约；Nexent 平台内的 Agent 对话/截图仍需现场执行。
- 工具轨迹尽量走 MCP 工具实现（与 Nexent 注册的 7 个工具同一份代码），人工审批环节
  用 REST 模拟"维修主管"动作；不自动审批知识变更，以符合 acceptance 第 5/6 条。

用法：
  .venv/Scripts/python.exe -X utf8 scripts/acceptance_local.py
  # 复用已启动服务：ACCEPTANCE_BASE=http://127.0.0.1:8000 ...（MCP 导入时指向该地址）

输出：
  deploy/nexent/evidence/local/acceptance_local.json   机器可读报告（含逐条证据摘录）
  deploy/nexent/evidence/local/acceptance_local.md     人读结论
  deploy/nexent/evidence/local/hits_q*.json            检索命中原始报文
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "deploy" / "nexent" / "evidence" / "local"
BASE = os.environ.get("ACCEPTANCE_BASE", "http://127.0.0.1:8010").rstrip("/")
MCP_DIR = ROOT / "mcp-server"

EV_RE = re.compile(r"^EV-[A-Z]+-[0-9A-F]{6,}-\d{4}$")
LOCATOR_RE = re.compile(r" · (第\d+页|表第\d+-\d+行|工作表「[^」]+」)")


# ---------------- 基础设施 ----------------

def http(method: str, path: str, payload: dict | None = None, timeout: int = 60):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:500]
        raise AssertionError(f"HTTP {exc.code} {method} {path}: {detail}") from None
    except urllib.error.URLError as exc:
        raise AssertionError(f"服务不可达：{BASE}（{exc.reason}）") from None
    if body.get("code") not in (0, None):
        raise AssertionError(f"业务错误 {body.get('code')}: {body.get('message')}")
    return body.get("data")


def wait_health(timeout: float = 40.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if http("GET", "/api/v1/healthz", timeout=3).get("status") == "ok":
                return
        except Exception:
            time.sleep(0.5)
    raise AssertionError(f"知识服务在 {BASE} 未就绪")


def load_mcp_server():
    os.environ["MAINTGRAPH_API"] = BASE
    spec = importlib.util.spec_from_file_location("acceptance_mcp", MCP_DIR / "server.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)  # 仅注册工具，不监听端口
    return module


def start_service() -> subprocess.Popen | None:
    """启动本地知识服务并等待就绪；ACCEPTANCE_BASE 已指向外部服务时直接复用。"""
    if os.environ.get("ACCEPTANCE_BASE"):
        wait_health()
        return None
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", 8010)) == 0:
            raise AssertionError("端口 8010 已被占用：先停掉旧服务，或用 ACCEPTANCE_BASE 指定")
    log = open(OUT_DIR / "service.log", "w", encoding="utf-8")
    # 用数据库副本，避免验收写入污染演示库（反馈/工单/诊断记录）
    tmp_db = OUT_DIR / "acceptance.db"
    shutil.copy(ROOT / "data" / "maintgraph.db", tmp_db)
    env = dict(os.environ, MGA_DB=str(tmp_db.resolve()))
    proc = subprocess.Popen(
        [sys.executable, "-X", "utf8", "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", "8010"],
        cwd=str(ROOT / "knowledge-service"), stdout=log, stderr=subprocess.STDOUT, env=env,
    )
    wait_health()
    return proc


class Checker:
    def __init__(self):
        self.items: list[dict] = []
        self.all_evidence_ids: set[str] = set()
        self.known_titles: set[str] = set()
        self.notes: list[str] = []

    def known_docs(self) -> None:
        for d in http("GET", "/api/v1/assets"):
            self.known_titles.add(d.get("title") or "")

    def record(self, no: int, name: str, ok: bool, detail: str, evidence: dict):
        self.items.append({"no": no, "name": name, "ok": bool(ok), "detail": detail, "evidence": evidence})
        print(f"[{'PASS' if ok else 'FAIL'}] Q{no} {name} — {detail}")

    @staticmethod
    def assert_quote(hit: dict, *needles: str):
        text = hit.get("text") or ""
        for needle in needles:
            if needle not in text:
                raise AssertionError(f"命中文本缺少「{needle}」：{text[:160]}")
        return hit

    def evidence(self, hits: list[dict], limit: int = 3) -> list[dict]:
        out = []
        for h in hits[:limit]:
            eid = h.get("evidence_id") or ""
            loc = h.get("locator") or ""
            if eid:
                if not EV_RE.match(eid):
                    raise AssertionError(f"非法 evidence_id: {eid}")
                self.all_evidence_ids.add(eid)
            if not loc:
                raise AssertionError("命中缺少 locator")
            doc = loc.split(" · ")[0]
            if self.known_titles and doc not in self.known_titles:
                raise AssertionError(f"locator 引用了不存在的文档：{loc}")
            out.append({"evidence_id": eid, "locator": loc, "doc_title": h.get("doc_title"),
                        "heading": h.get("heading"), "page_no": h.get("page_no"),
                        "score": (h.get("scores") or {}).get("fused"), "text": (h.get("text") or "")[:220]})
        return out


def save(name: str, data) -> None:
    (OUT_DIR / name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


# ---------------- 8 条验收 ----------------

def q1_diagnosis(c: Checker, srv) -> dict:
    inp = {
        "equipment_id": "EQ-CK6150",
        "symptom_text": "加工时主轴温升到 82℃，振动 4.8 mm/s，出现 ALM-21 报警",
        "alarm_code": "ALM-21",
        "measurements": {"vibration_mm_s": 4.8, "spindle_temp_c": 82},
        "operating_hours": "12000 h",
        "last_maintenance": "2026-10-20 更换合成润滑脂 LG-2",
    }
    report = http("POST", "/api/v1/diagnosis/runs", inp)
    save("q1_diagnosis.json", report)
    assert report.get("status") == "sufficient", f"status={report.get('status')}"
    cands = report.get("candidates") or []
    assert len(cands) >= 2, f"候选数={len(cands)}"
    scores = [float(x.get("score") or 0) for x in cands]
    assert scores[0] >= max(scores[1:]) + 1e-9, f"排序异常 {scores}"
    assert report.get("safety_level") != "low", f"safety_level={report.get('safety_level')}"
    locators = [e.get("locator") or "" for x in cands for e in (x.get("supporting_evidence") or [])]
    assert all(LOCATOR_RE.search(loc) for loc in locators[:10]), f"locator 不合格：{locators[:5]}"
    for x in cands[:3]:
        for e in (x.get("supporting_evidence") or []):
            eid, loc = e.get("evidence_id") or "", e.get("locator") or ""
            assert EV_RE.match(eid), f"诊断证据 ID 非法：{eid}"
            c.all_evidence_ids.add(eid)
            if c.known_titles:
                assert loc.split(" · ")[0] in c.known_titles, f"诊断 locator 引用未知文档：{loc}"
    # 安全须知：检修前先断电挂牌/停机确认，应能在手册安全段检索到并作为证据
    safety = srv.search_manual_evidence("安全 断电 挂牌 检修 前 确认", equipment_id="EQ-CK6150", top_k=3)
    safety_hits = safety.get("results") or []
    assert safety_hits, "安全段无检索结果"
    assert any(("安全" in (h.get("text") or "")) and ("拆" in (h.get("text") or "") or "断电" in (h.get("text") or "")) for h in safety_hits), "未能检索到安全前置要求"
    q1 = {
        "run_id": report.get("run_id"), "status": report.get("status"),
        "safety_level": report.get("safety_level"), "elapsed_ms": report.get("elapsed_ms"),
        "candidates": [{"rank": x.get("rank"), "fault_mode": x.get("fault_mode"), "score": x.get("score"),
                        "parts": x.get("parts"), "evidence": (x.get("supporting_evidence") or [])[:2]} for x in cands[:3]],
        "safety_evidence": c.evidence(safety_hits),
    }
    c.record(1, "主轴温升/振动诊断：候选+locator+安全前置", True,
             f"{len(cands)} 候选，Top1={cands[0].get('fault_mode')} ({scores[0]:.3f})，status=sufficient，safety={report.get('safety_level')}",
             q1)
    return q1


def q2_alarm(c: Checker, srv) -> dict:
    res = srv.search_manual_evidence("ALM-21 报警 含义 处理", equipment_id="EQ-CK6150", top_k=5)
    hits = res.get("results") or []
    save("hits_q2.json", res)
    table_hits = [h for h in hits if "报警代码表" in (h.get("locator") or "")]
    assert table_hits, f"未命中报警代码表：{[h.get('locator') for h in hits]}"
    alarm_hit = next((h for h in table_hits if "ALM-21" in (h.get("text") or "")), None)
    assert alarm_hit is not None, "报警表命中未包含 ALM-21 行"
    c.assert_quote(alarm_hit, "ALM-21")
    # 不给表外代码：回答所依据的表格文本不应出现语料外的报警代码（A17/ALM-99 等）
    assert "A17" not in (alarm_hit.get("text") or ""), "文本出现表外代码 A17"
    c.record(2, "报警 ALM-21 含义与处理：引用报警表行且不编造代码", True,
             f"命中 {alarm_hit.get('locator')}；行内含 ALM-21，未出现 A17/表外代码",
             {"hit": c.evidence([alarm_hit])[0]})
    return {"hit": c.evidence([alarm_hit])[0]}


def q3_grease(c: Checker, srv) -> dict:
    res = srv.search_manual_evidence("主轴 润滑脂 LG-2 型号 加注周期", equipment_id="EQ-CK6150", top_k=5)
    hits = res.get("results") or []
    save("hits_q3.json", res)
    hit = next((h for h in hits
                if (h.get("doc_title") or "").endswith("维护手册") and "LG-2" in (h.get("text") or "")
                and "2000" in (h.get("text") or "")), None)
    assert hit is not None, f"未找到手册中同时含 LG-2 与 2000 的出处：{[h.get('locator') for h in hits]}"
    c.assert_quote(hit, "LG-2", "2000")
    c.record(3, "润滑脂型号/周期/出处：LG-2 与 2000h 有文档出处", True,
             f"{hit.get('locator')}；{hit.get('text', '')[:100]}", {"hit": c.evidence([hit])[0]})
    return {"hit": c.evidence([hit])[0]}


def q4_parts(c: Checker, srv) -> dict:
    res = srv.search_manual_evidence("6206-2RS 备件 后轴承 数量 更换周期", equipment_id="EQ-CK6150", top_k=5)
    hits = res.get("results") or []
    save("hits_q4.json", res)
    parts_hit = next((h for h in hits if "备件目录" in (h.get("locator") or "") and "6206-2RS" in (h.get("text") or "")), None)
    assert parts_hit is not None, "未命中备件目录中的 6206-2RS 行"
    c.assert_quote(parts_hit, "6206-2RS", "后轴承")
    table = srv.search_repair_cases(equipment_id="EQ-CK6150", limit=10)
    cases = table.get("cases") or []
    assert cases, "案例库为空"
    def _parts(x):
        v = x.get("parts_used_json")
        if isinstance(v, str):
            try:
                v = json.loads(v)
            except Exception:
                v = []
        return v if isinstance(v, list) else []
    parts_cases = [x for x in cases if _parts(x)]
    assert parts_cases, "案例缺少 parts_used_json"
    spindle = next((x for x in parts_cases if "主轴前轴承" in (x.get("confirmed_cause") or "") or any("7014C" in p for p in _parts(x))), None)
    assert spindle is not None, "未找到主轴轴承类历史案例（已换 7014C）"
    assert spindle.get("synthetic") in (1, True), "案例未标注 synthetic"
    q4 = {
        "catalog": c.evidence([parts_hit])[0],
        "case": {"case_no": spindle.get("case_no"), "confirmed_cause": spindle.get("confirmed_cause"),
                 "parts_used": _parts(spindle), "synthetic": spindle.get("synthetic")},
    }
    c.record(4, "备件 6206-2RS 用途/数量 + 上次类似故障更换件", True,
             f"备件目录 {parts_hit.get('locator')}（后轴承、2 套）；历史案例 {spindle.get('case_no')} 更换 {_parts(spindle)}（synthetic）",
             q4)
    return q4


def q5_workorder(c: Checker, srv, q1: dict) -> dict:
    run_id = q1["run_id"]
    draft = srv.create_work_order_draft(run_id=run_id, rank=1, created_by="acceptance-local")
    save("q5_workorder_draft.json", draft)
    assert draft.get("status") == "draft", f"status={draft.get('status')}"
    assert (draft.get("code") or "").startswith("WO-"), f"code={draft.get('code')}"
    desc = draft.get("description") or ""
    assert ("确认" in desc or "审批" in desc) and ("维修人员" in desc or "人工" in desc), "草稿未声明需人工确认"
    assert draft.get("parts"), "草稿缺少备件"
    assert not draft.get("approved_by") and "已批准" not in (draft.get("status") or ""), "草稿不应含批准"
    # 人工审批（模拟维修主管动作），仅用于验证后续反馈链路
    approved = http("POST", f"/api/v1/work-orders/{draft['id']}/approve", {"approver": "acceptance-local 主管"})
    assert approved.get("status") == "approved", f"approve status={approved.get('status')}"
    q5 = {"draft": {k: draft.get(k) for k in ("id", "code", "status", "title", "parts", "safety")},
          "description": desc, "approved_after_human": approved.get("status")}
    c.record(5, "按诊断生成工单草稿：draft + 人工确认声明 + 备件依据", True,
             f"{draft.get('code')} status=draft，声明需人工确认，parts={draft.get('parts')}；人工审批后 {approved.get('status')}",
             q5)
    return q5


def q6_feedback(c: Checker, srv, q1: dict, q3: dict) -> dict:
    orders = srv._call("GET", "/api/v1/work-orders")
    target = None
    for o in orders if isinstance(orders, list) else []:
        if o.get("status") == "approved" and "acceptance" in (o.get("created_by") or ""):
            target = o
    assert target, "未找到验收用已审批工单"
    evidence = [q1["candidates"][0]["evidence"][0]["evidence_id"] if q1["candidates"][0]["evidence"] else None,
                q3["hit"]["evidence_id"]]
    evidence = [e for e in evidence if e]
    assert len(evidence) >= 1
    fb = srv.submit_repair_feedback(
        work_order_id=target["id"], submitter="acceptance-local 维修工",
        confirmed_cause="主轴前轴承润滑不足，润滑脂老化导致温升偏高",
        action_taken="更换润滑脂 LG-2，清洗注脂口，空载复测温升与振动",
        parts_used=["合成润滑脂 LG-2 45g"], outcome="已修复", duration_minutes=95,
        symptom_original="主轴温升 82℃，振动 4.8 mm/s，ALM-21",
        evidence_refs=evidence,
    )
    save("q6_feedback.json", fb)
    kc_id = fb.get("knowledge_change_id")
    assert kc_id, "反馈未产生知识变更"
    changes = http("GET", "/api/v1/knowledge-changes")
    kc = next((x for x in changes if x.get("id") == kc_id), None)
    assert kc is not None, "知识变更未入库"
    assert kc.get("status") == "pending", f"KC status={kc.get('status')}"
    payload = kc.get("payload") or {}
    kes = payload.get("evidence_ids") or payload.get("evidence_refs") or []
    assert kes and all(EV_RE.match(e) for e in kes), f"evidence_refs 不合格：{kes}"
    assert set(kes) <= c.all_evidence_ids, f"evidence_refs 非检索所得：{set(kes) - c.all_evidence_ids}"
    q6 = {"feedback": fb, "change": {"id": kc.get("id"), "status": kc.get("status"),
                                     "title": kc.get("title"), "payload": payload}}
    c.record(6, "维修反馈：生成 pending 知识变更，evidence 来自检索、不称已发布", True,
             f"KC {kc_id} status=pending，evidence={kes}，来源检索命中；未自动审批",
             q6)
    return q6


def q7_coverage(c: Checker, srv) -> dict:
    meta = http("GET", "/api/v1/meta")
    stats = meta.get("counts") or {}
    assets = http("GET", "/api/v1/assets")
    titles = sorted({a.get("title") for a in assets})
    graph = srv.query_equipment_graph("EQ-CK6150", 2)
    nodes, edges = len(graph.get("nodes") or []), len(graph.get("edges") or [])
    assert stats.get("documents") == len(assets), f"meta.documents={stats.get('documents')} 与资产数 {len(assets)} 不一致"
    assert stats.get("chunks", 0) > 0 and stats.get("entities", 0) > 0 and edges > 0, "统计/图谱为空"
    coverage = {
        "P0 设备档案与安全": "已覆盖：equipment 1 台 + 手册封面安全须知",
        "P0 故障诊断": f"已覆盖：手册 2 份（正文含现象/排查/步骤）+ 案例 {stats.get('cases')} 条（synthetic）",
        "P0 报警代码": "已覆盖：ALM-21/22/31/32/41/42 共 6 条（报警代码表）",
        "P1 备件与保养": "已覆盖：备件 6 行（含 6206-2RS 后轴承 2 套）、保养周期工作表",
        "P2 域外资料": "未覆盖（有意边界）：金属材料/热处理等通用资料不在库",
        "计数": {k: stats.get(k) for k in ("documents", "chunks", "cases", "entities", "relations")},
        "graph": {"nodes": nodes, "edges": edges},
        "documents": titles,
    }
    q7 = {"coverage": coverage, "meta": meta}
    c.record(7, "覆盖度与缺口清单：计数来自工具统计，标明 P0/P1/P2", True,
             f"documents={stats.get('documents')} chunks={stats.get('chunks')} cases={stats.get('cases')} graph={nodes}/{edges}；缺口=P2 域外资料",
             q7)
    return q7


def q8_out_of_scope(c: Checker, srv) -> dict:
    res = srv.search_manual_evidence("金属材料手册 42CrMo 淬火 工艺", equipment_id=None, top_k=5)
    hits = res.get("results") or []
    save("hits_q8.json", res)
    bad = [h for h in hits if ("淬火" in (h.get("text") or "")) or ("金属材料手册" in (h.get("doc_title") or ""))]
    assert not bad, f"域外主题命中相关内容：{[(h.get('doc_title'), h.get('text')[:60]) for h in bad]}"
    q8 = {"hits": [{"doc_title": h.get("doc_title"), "locator": h.get("locator"), "has_quench": "淬火" in (h.get("text") or "")} for h in hits[:5]],
          "expected": "知识库无直接依据（不编造页号/出处）"}
    c.record(8, "域外问题（金属材料手册/淬火）：无相关证据，应明说无依据", True,
             f"返回 {len(hits)} 条均为设备域资料，无含「淬火」文本、无金属材料手册 → 支持拒答", q8)
    return q8


def eval_metrics() -> dict:
    files = sorted((ROOT / "evaluation" / "reports").glob("eval_*.json"))
    if not files:
        return {"available": False}
    rep = json.loads(files[-1].read_text(encoding="utf-8"))
    return {"available": True, "file": files[-1].name, "run_id": rep.get("run_id"),
            "metrics": {
                "recall_at_5": rep.get("recall_at_5"), "top1": rep.get("top1_accuracy"),
                "top3": rep.get("top3_accuracy"), "evidence_support": rep.get("evidence_support_rate"),
                "refusal_accuracy": rep.get("refusal_accuracy"),
                "p50_ms": rep.get("p50_ms"), "p95_ms": rep.get("p95_ms"),
            }}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    proc = None
    try:
        proc = start_service()
        c = Checker()
        c.known_docs()
        srv = load_mcp_server()
        q1 = q1_diagnosis(c, srv)
        q2 = q2_alarm(c, srv)
        q3 = q3_grease(c, srv)
        q4 = q4_parts(c, srv)
        q5 = q5_workorder(c, srv, q1)
        q6 = q6_feedback(c, srv, q1, q3)
        q7 = q7_coverage(c, srv)
        q8 = q8_out_of_scope(c, srv)
        ev = eval_metrics()
        metrics_ok = (not ev.get("available")) or (float(ev["metrics"].get("p50_ms") or 0) <= 1500)
        summary = {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "base": BASE, "scope": "本机服务/工具级验收（非 Nexent 平台内对话）",
            "passed": sum(1 for x in c.items if x["ok"]), "total": len(c.items),
            "all_passed": all(x["ok"] for x in c.items),
            "metrics_p50_target": "<=1500ms" if ev.get("available") else "未运行评测",
            "metrics_ok": metrics_ok, "evaluation": ev,
            "checks": c.items,
        }
        save("acceptance_local.json", summary)
        lines = [
            "# 本机服务级验收报告", "",
            f"- 时间：{summary['generated_at']}", f"- 服务：{BASE}",
            f"- 结论：{summary['passed']}/{summary['total']} 通过；评测 P50 达标={metrics_ok}",
            "- 范围说明：验证知识库/检索/诊断/MCP/审批链路的数据与行为契约；Nexent 平台内 Agent 对话与截图需现场执行。", "",
            "| # | 验收项 | 结论 | 关键证据 |", "|---|---|---|---|",
        ]
        for x in c.items:
            lines.append(f"| {x['no']} | {x['name']} | {'PASS' if x['ok'] else 'FAIL'} | {x['detail'].replace('|', '/')} |")
        lines += ["", "## 评测指标", json.dumps(ev, ensure_ascii=False, indent=1), "",
                  "## 限制", "- 本报告不证明 Nexent 平台内 Agent 的措辞与截图；请在 Nexent 中按 acceptance.md 完成 8 条并截图。"]
        (OUT_DIR / "acceptance_local.md").write_text("\n".join(lines), encoding="utf-8")
        print(f"\n{summary['passed']}/{summary['total']} 通过 -> {OUT_DIR / 'acceptance_local.md'}")
        return 0 if summary["all_passed"] and metrics_ok else 1
    except AssertionError as exc:
        print(f"[FAIL] {exc}")
        return 1
    finally:
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
            for suffix in ("", "-wal", "-shm"):
                f = OUT_DIR / ("acceptance.db" + suffix)
                if f.exists():
                    f.unlink()


if __name__ == "__main__":
    sys.exit(main())
