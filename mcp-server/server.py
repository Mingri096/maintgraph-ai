"""机维智链 MaintGraph AI · MCP 工具服务

把知识服务的 10 个能力以 MCP 工具暴露给 Agent 平台（Nexent / Claude Desktop / 任意 MCP 客户端）：

只读工具（初赛最小集至少 3 个）：
  1. get_equipment_profile     设备档案
  2. search_manual_evidence    手册/证据检索
  3. search_repair_cases       维修案例检索
  4. query_equipment_graph     图谱邻域查询（<=3 跳）

受控写入工具（写操作一律人工审批，不直接进正式区）：
  5. create_work_order_draft   生成工单草稿（draft）
  6. submit_repair_feedback    提交维修反馈（自动生成待审知识变更）
  7. propose_knowledge_update  提交知识更新提案（pending）\n  8. run_diagnosis             运行故障诊断（生成诊断运行 RUN-xxx）\n  9. list_work_orders           工单列表（draft/approved）\n  10. audit_knowledge_coverage  知识库覆盖度审计（P0-P2 缺口）

启动：
  python mcp-server/server.py            # stdio，供 MCP 客户端拉起
  MCP_TRANSPORT=streamable-http python mcp-server/server.py   # HTTP 模式

环境变量：
  MAINTGRAPH_API       知识服务地址，默认 http://127.0.0.1:8000
  MCP_TRANSPORT        stdio（默认）| streamable-http | sse
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

API = os.environ.get("MAINTGRAPH_API", "http://127.0.0.1:8000").rstrip("/")

# SSE 经公网隧道暴露时，Host 头不是 localhost：优先整体关闭 DNS rebinding 校验
# （隧道域名会变化，白名单跟不上），否则按白名单放行。默认仍只允许本机。
_allowed_hosts = [
    h.strip() for h in os.environ.get("MCP_ALLOWED_HOSTS", "").split(",") if h.strip()
]
if os.environ.get("MCP_DISABLE_DNS_REBINDING", "") in {"1", "true", "yes"}:
    _transport_security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
elif _allowed_hosts:
    _transport_security = TransportSecuritySettings(
        allowed_hosts=_allowed_hosts, allowed_origins=_allowed_hosts
    )
else:
    _transport_security = TransportSecuritySettings()

mcp = FastMCP(
    "maintgraph-ai",
    host=os.environ.get("MCP_HOST", "127.0.0.1"),
    port=int(os.environ.get("MCP_PORT", "8765")),
    transport_security=_transport_security,
)


def _call(method: str, path: str, payload: dict | None = None, timeout: int = 30):
    """调用知识服务 REST，拆统一信封 {code,message,request_id,data,page}。"""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        API + path, data=data, method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:400]
        raise RuntimeError(f"知识服务 HTTP {exc.code}: {detail}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"知识服务不可达（{API}）：{exc.reason}") from None
    code = body.get("code")
    if code not in (0, None):
        raise RuntimeError(f"知识服务错误 {code}: {body.get('message')}")
    return body.get("data")


# ---------------- 只读工具 ----------------
@mcp.tool()
def get_equipment_profile(equipment_id: str) -> dict:
    """查询设备档案（只读）。

    Args:
        equipment_id: 设备 ID，例如 EQ-CK6150。
    Returns:
        设备基本信息、属性、关联文档与最近诊断。
    """
    return _call("GET", f"/api/v1/equipment/{equipment_id}")


@mcp.tool()
def search_manual_evidence(query: str, equipment_id: str | None = None, top_k: int = 5) -> dict:
    """检索手册/证据片段（只读，四通道融合：向量 + BM25 + 案例 + 图谱）。

    Args:
        query: 故障现象或问题描述，例如「主轴异响 振动增大」。
        equipment_id: 限定设备 ID；为空则全库检索。
        top_k: 返回条数，1-20，默认 5。
    Returns:
        evidence 列表，每条带 locator（文档·页码·小节）与四通道分数。
    """
    top_k = max(1, min(int(top_k), 20))
    return _call("POST", "/api/v1/search",
                 {"query": query, "equipment_id": equipment_id, "top_k": top_k})


@mcp.tool()
def search_repair_cases(equipment_id: str | None = None, limit: int = 10) -> dict:
    """检索历史维修案例（只读，合成数据均已标注 synthetic）。

    Args:
        equipment_id: 限定设备 ID；为空则全库。
        limit: 返回条数上限，默认 10。
    """
    qs = []
    if equipment_id:
        qs.append(f"equipment_id={urllib.parse.quote(equipment_id)}")
    data = _call("GET", "/api/v1/cases" + (("?" + "&".join(qs)) if qs else ""))
    if isinstance(data, list):
        return {"cases": data[: max(1, int(limit))], "total": len(data)}
    return data


@mcp.tool()
def query_equipment_graph(equipment_id: str, max_hops: int = 2) -> dict:
    """查询设备知识图谱邻域（只读）。

    Args:
        equipment_id: 设备 ID，例如 EQ-CK6150。
        max_hops: 图遍历跳数，1-3，默认 2。
    Returns:
        nodes（含 hop 与证据）、edges（含证据）。
    """
    max_hops = max(1, min(int(max_hops), 3))
    return _call("GET", f"/api/v1/graph/equipment/{equipment_id}?max_hops={max_hops}")


# ---------------- 受控写入工具 ----------------
@mcp.tool()
def create_work_order_draft(run_id: str = "", rank: int = 1, created_by: str = "mcp-agent") -> dict:
    """从诊断报告生成工单草稿（受控写入：只创建 draft，需人工审批后才生效）。

    Args:
        run_id: 诊断运行 ID，例如 RUN-XXXXXXXX；留空或格式无效时自动采用最近一次诊断运行。
        rank: 采用第几候选（1-3），默认 1。
        created_by: 创建者标识。
    """
    rid = (run_id or "").strip()
    if not rid.upper().startswith("RUN-"):
        rows = _call("GET", "/api/v1/diagnosis/runs")
        rows = rows if isinstance(rows, list) else (rows or {}).get("runs") or (rows or {}).get("data") or []
        rid = (rows[0] or {}).get("id", "") if rows else ""
    if not rid:
        raise ValueError("没有可用的诊断运行，请先调用 run_diagnosis 生成")
    return _call("POST", "/api/v1/work-orders/drafts",
                 {"run_id": rid, "rank": int(rank), "created_by": created_by})


@mcp.tool()
def submit_repair_feedback(
    work_order_id: str, submitter: str,
    confirmed_cause: str | None = None, action_taken: str | None = None,
    parts_used: list[str] | None = None, outcome: str | None = None,
    duration_minutes: int | None = None, symptom_original: str | None = None,
    evidence_refs: list[str] | None = None,
) -> dict:
    """提交维修反馈（受控写入：只写入待审知识变更，不直接改正式区）。

    Args:
        work_order_id: 已审批的工单 ID。
        submitter: 提交人。
        confirmed_cause: 确认原因。
        action_taken: 处置动作。
        parts_used: 更换备件列表。
        outcome: 结果（已修复/待观察等）。
        duration_minutes: 维修耗时（分钟）。
        symptom_original: 原始现象。
        evidence_refs: 引用证据 ID 列表。
    Returns:
        {feedback_id, knowledge_change_id}
    """
    return _call("POST", "/api/v1/repair-feedback", {
        "work_order_id": work_order_id, "submitter": submitter,
        "confirmed_cause": confirmed_cause, "action_taken": action_taken,
        "parts_used": parts_used or [], "outcome": outcome,
        "duration_minutes": duration_minutes, "symptom_original": symptom_original,
        "evidence_refs": evidence_refs or [],
    })


@mcp.tool()
def run_diagnosis(
    equipment_id: str, symptom_text: str,
    alarm_code: str | None = None, measurements: dict | None = None,
    operating_context: str | None = None, operating_hours: str | None = None,
    last_maintenance: str | None = None,
) -> dict:
    """运行一次故障诊断（生成诊断运行 RUN-xxxxxxxx，供开草稿引用）。

    Args:
        equipment_id: 设备 ID，例如 EQ-CK6150。
        symptom_text: 现象描述（温度、振动、异响等）。
        alarm_code: 报警代码，例如 ALM-21。
        measurements: 测量值字典，例如 {"temperature_c": 82, "vibration_mm_s": 4.8}。
        operating_context: 工况说明。
        operating_hours: 运行小时数说明。
        last_maintenance: 上次保养说明。
    Returns:
        {id, status, equipment, candidates:[{rank,fault_mode,score,...}], ...}
        其中 id 形如 RUN-XXXXXXXX，可直接传给 create_work_order_draft 的 run_id。
    """
    payload = {
        "equipment_id": equipment_id, "symptom_text": symptom_text,
        "alarm_code": alarm_code, "measurements": measurements or {},
        "operating_context": operating_context, "operating_hours": operating_hours,
        "last_maintenance": last_maintenance,
    }
    return _call("POST", "/api/v1/diagnosis/runs", payload)


@mcp.tool()
def list_work_orders() -> dict:
    """列出全部工单（含 draft/approved 状态），用于反馈类问题找到可引用的工单。

    Returns:
        {"work_orders": [{id,code,equipment_id,run_id,title,status,...}]}
    """
    data = _call("GET", "/api/v1/work-orders")
    rows = data if isinstance(data, list) else (data or {}).get("work_orders") or data.get("data") or []
    return {"work_orders": rows, "total": len(rows)}


@mcp.tool()
def audit_knowledge_coverage(equipment_id: str | None = None) -> dict:
    """知识库覆盖度审计（只读）：统计文档/分块/图谱/案例覆盖，输出 P0-P1-P2 缺口与抽样。

    Args:
        equipment_id: 可选，限定设备，例如 EQ-CK6150。
    Returns:
        {documents, chunks, graph, cases, gaps:[{priority,title,detail,action}], sampling}
    """
    d = _call("GET", "/api/v1/knowledge/coverage" + (f"?equipment_id={equipment_id}" if equipment_id else "")) or {}
    keep = {k: d.get(k) for k in ("documents", "chunks", "graph", "cases", "knowledge_changes")}
    gaps = [{"priority": g.get("priority"), "title": g.get("title"), "action": g.get("action")}
            for g in (d.get("gaps") or [])]
    return {"summary": keep, "gaps": gaps, "checked_at": d.get("checked_at")}


@mcp.tool()
def propose_knowledge_update(
    title: str, summary: str = "", equipment_id: str | None = None,
    evidence_ids: list[str] | None = None, proposer: str = "mcp-agent",
) -> dict:
    """提交知识更新提案（受控写入：进入 pending 队列，人工审核后才发布并产生新知识版本）。

    Args:
        title: 提案标题，例如「主轴轴承磨损 新增判据：振动 4.5mm/s 且温升 >8℃」。
        summary: 依据与影响说明。
        equipment_id: 关联设备 ID。
        evidence_ids: 支撑证据 ID 列表（必须来自检索结果，不得凭空引用）。
        proposer: 提案人。
    """
    return _call("POST", "/api/v1/knowledge-changes", {
        "title": title, "summary": summary, "equipment_id": equipment_id,
        "evidence_ids": evidence_ids or [], "proposer": proposer,
    })


def main() -> None:
    transport = os.environ.get("MCP_TRANSPORT", "stdio")
    if transport == "stdio":
        mcp.run(transport="stdio")
    else:
        # sse / streamable-http：供 Nexent（Docker 部署）等远程 MCP 客户端接入
        mcp.run(transport=transport)


if __name__ == "__main__":
    main()
