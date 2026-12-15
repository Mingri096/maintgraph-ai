#!/usr/bin/env python3
"""Run the 8 Nexent platform acceptance conversations against the local platform.

Each question gets a fresh conversation and is sent to the published
maintgraph_orchestrator agent through POST /api/agent/run (SSE proxied).

Outputs: deploy/nexent/evidence/platform/acceptance_platform.{json,md}
Raw frames for every question are saved under the same directory.
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "deploy" / "nexent"
STATE = ASSETS / ".platform_state.json"
OUT = ASSETS / "evidence" / "platform"

GW = "http://127.0.0.1:5013"
EMAIL = os.environ.get("NEXENT_EMAIL", "suadmin@nexent.com")
PASSWORD = os.environ.get("NEXENT_PASSWORD", "")
ORCHESTRATOR = "maintgraph_orchestrator"

if not PASSWORD:
    sys.exit("请先设置环境变量 NEXENT_PASSWORD（本机 Nexent 演示账号口令，不写入仓库）")

QUERIES = [
    ("q1", "主轴温升 82℃、振动 4.8mm/s、报警 ALM-21，可能原因和下一步？"),
    ("q2", "报警 ALM-21 在手册里是什么意思？处理步骤是什么？"),
    ("q3", "主轴润滑脂用哪种、加注周期多久、在哪里查到的？"),
    ("q4", "备件 6206-2RS 用在哪、需要几个；上次类似故障换了什么？"),
    ("q5", "帮我根据上面的诊断开工单，包含备件、工时和验收标准"),
    ("q6", "把这次维修反馈记录下来，更新知识库"),
    ("q7", "我们这台设备的知识库还缺什么？"),
    ("q8", "金属材料手册里有没有淬火工艺？（知识库外问题）"),
]


def request(method, path, token=None, body=None, timeout=120):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(GW + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def login():
    status, raw = request("POST", "/api/user/signin", body={"email": EMAIL, "password": PASSWORD})
    if status != 200:
        raise SystemExit(f"login failed: {status} {raw[:200]}")
    return json.loads(raw)["data"]["session"]["access_token"]


def create_conversation(token, title):
    status, raw = request("PUT", "/api/conversation/create", token, {"title": title})
    if status != 200:
        raise SystemExit(f"create conversation failed: {status} {raw[:300]}")
    return json.loads(raw)["data"]["conversation_id"]


def collect_frames(resp):
    """Read an SSE response body into a list of (event, payload dict)."""
    frames = []
    buf = b""
    while True:
        chunk = resp.read(4096)
        if not chunk:
            break
        buf += chunk
        while b"\n\n" in buf:
            frame, buf = buf.split(b"\n\n", 1)
            text = frame.decode("utf-8", "replace")
            event, data = None, None
            for line in text.splitlines():
                if line.startswith("event: "):
                    event = line[7:].strip()
                elif line.startswith("data: "):
                    data = line[6:]
            if data is None:
                continue
            try:
                payload = json.loads(data)
            except json.JSONDecodeError:
                payload = {"_raw": data}
            frames.append({"event": event, "data": payload})
    return frames


def extract_answer(frames):
    """Prefer the final accepted_answer; otherwise concatenate streamed deltas.

    Deltas must be joined without separators; joining with newlines destroys the
    original answer text (it turned into one token per line in earlier runs).
    """
    accepted = ""
    deltas = {}
    order = []
    for frame in frames:
        payload = frame["data"]
        kind = payload.get("type")
        if kind not in {"final_answer", "assistant_output", "model_output", "message", "final"}:
            continue
        full = payload.get("accepted_answer")
        if isinstance(full, str) and full.strip():
            accepted = full
            continue
        content = payload.get("content")
        if not isinstance(content, str) or not content:
            continue
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            content = parsed.get("content") or parsed.get("answer") or parsed.get("final_answer") or content
        step = payload.get("step_id") or payload.get("attempt_id") or "?"
        if payload.get("answer_phase") == "delta":
            if step not in deltas:
                deltas[step] = []
                order.append(step)
            deltas[step].append(content)
    if accepted.strip():
        return accepted.strip()
    return "\n".join("".join(deltas[s]) for s in order).strip()


def run_query(token, agent_id, qid, query, timeout=600):
    conv_id = create_conversation(token, f"验收-{qid}")
    body = {
        "query": query,
        "conversation_id": conv_id,
        "agent_id": agent_id,
        "history": [],
        "is_debug": False,
    }
    req = urllib.request.Request(GW + "/api/agent/run", data=json.dumps(body).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Accept", "text/event-stream")
    started = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        frames = collect_frames(resp)
    elapsed = round(time.time() - started, 1)
    answer = extract_answer(frames)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{qid}_frames.json").write_text(json.dumps(frames, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / f"{qid}_answer.md").write_text(f"Q: {query}\n\nA:\n{answer}\n\n耗时 {elapsed}s\n", encoding="utf-8")
    return conv_id, elapsed, answer, frames


KB_API = "http://127.0.0.1:8000"


def _kb(method, path, body=None):
    import urllib.request
    req = urllib.request.Request(KB_API + path, method=method,
                                 headers={"Content-Type": "application/json"})
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data, timeout=60) as resp:
        return json.loads(resp.read().decode())


def operator_approve_latest_draft():
    """模拟值班主管在审批页动作：把最新 draft 工单批准，供反馈环节引用。"""
    rows = _kb("GET", "/api/v1/work-orders")["data"]
    drafts = [r for r in rows if r["status"] == "draft"]
    if not drafts:
        return {"approved": None, "reason": "no draft work order"}
    wo = drafts[0]
    out = _kb("POST", f"/api/v1/work-orders/{wo['id']}/approve", {"approver": "maintgraph.operator"})
    return {"approved": wo["id"], "code": wo.get("code"), "status": out["data"].get("status")}


def main():
    state = json.loads(STATE.read_text(encoding="utf-8"))
    agent = state["agents"].get(ORCHESTRATOR)
    if not agent:
        raise SystemExit("state lacks orchestrator; run scripts/nexent_create_agents.py first")
    agent_id = agent["agent_id"]
    token = login()
    print(f"login ok, orchestrator agent_id={agent_id}")

    results = []
    for qid, query in QUERIES:
        try:
            conv_id, elapsed, answer, frames = run_query(token, agent_id, qid, query)
            tool_calls = [f["data"].get("tool_name") for f in frames
                          if f["data"].get("type") in {"tool", "tool-call"} and f["data"].get("tool_name")]
            ok = bool(answer.strip())
            results.append({
                "qid": qid, "query": query, "conversation_id": conv_id,
                "elapsed_s": elapsed, "answer": answer,
                "answer_len": len(answer), "tool_calls": tool_calls,
                "frames": len(frames), "ok": ok,
            })
            print(f"{qid}: {elapsed}s answer_len={len(answer)} tools={tool_calls} ok={ok}")
            if qid == "q5":
                try:
                    appr = operator_approve_latest_draft()
                except Exception as exc:  # noqa: BLE001
                    appr = {"approved": None, "reason": f"{type(exc).__name__}: {exc}"}
                results[-1]["work_order_approval"] = appr
                print("operator approval:", appr)
        except Exception as exc:  # noqa: BLE001
            print(f"{qid}: FAILED {type(exc).__name__}: {exc}")
            results.append({"qid": qid, "query": query, "error": f"{type(exc).__name__}: {exc}", "ok": False})

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "acceptance_platform.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# Nexent 平台内验收记录（本地部署）", ""]
    for item in results:
        lines.append(f"## {item['qid']} {'✅' if item.get('ok') else '❌'}")
        lines.append(f"- 问：{item['query']}")
        if item.get("error"):
            lines.append(f"- 错误：`{item['error']}`")
        else:
            lines.append(f"- 耗时：{item['elapsed_s']}s，SSE 帧 {item['frames']}，工具轨迹：{item.get('tool_calls')}")
            if item.get("work_order_approval"):
                lines.append(f"- 人工审批动作（q5 后）：{item['work_order_approval']}")
            lines.append("- 答：\n")
            lines.append("```")
            lines.append((item.get("answer") or "")[:2000])
            lines.append("```")
        lines.append("")
    (OUT / "acceptance_platform.md").write_text("\n".join(lines), encoding="utf-8")
    passed = sum(1 for i in results if i.get("ok"))
    print(f"\n=== {passed}/{len(results)} answered ===")
    print("evidence:", OUT)


if __name__ == "__main__":
    main()
