#!/usr/bin/env python3
"""Update the already-published maintgraph agents with the new prompts and publish v2.

Run:  .venv/Scripts/python.exe -X utf8 scripts/nexent_update_agents.py
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "deploy" / "nexent"
STATE = ASSETS / ".platform_state.json"
sys.path.insert(0, str(ROOT / "scripts"))

from nexent_create_agents import api, get_models, login, parse_agent_md  # noqa: E402

FILES = {
    "knowledge_agent": "knowledge-agent.md",
    "diagnosis_agent": "diagnosis-agent.md",
    "maintenance_planner": "maintenance-planner.md",
    "knowledge_curator": "knowledge-curator.md",
    "maintgraph_orchestrator": "orchestrator.md",
}
SUB_ORDER = ["knowledge_agent", "diagnosis_agent", "maintenance_planner", "knowledge_curator"]
NOTE = "机维智链 %s 提示词修订 v3.8（场景路由与副作用纪律）"
MAX_STEPS = {
    "knowledge_agent": 20,
    "diagnosis_agent": 20,
    "maintenance_planner": 20,
    "knowledge_curator": 20,
    "maintgraph_orchestrator": 40,
}


def main():
    state = json.loads(STATE.read_text(encoding="utf-8"))
    token = login()
    # 动态工具映射：以平台当前 maintgraph-ai MCP 工具为准（包含后续新增工具）
    status, body = api("GET", "/api/tool/list", token)
    rows = body.get("data") if isinstance(body, dict) else body
    tool_map = {t["name"]: int(t["tool_id"]) for t in (rows or [])
                if t.get("source") == "mcp" and t.get("usage") == "maintgraph-ai"}
    print("tool_map:", tool_map)
    models = get_models(token)
    model_id = None
    for model in models:
        if model.get("model_name") == "qwen2.5:7b-instruct":
            model_id = int(model["model_id"])
    if model_id is None:
        raise SystemExit("ollama model record not found")

    def resolve_tools(name):
        spec = parse_agent_md(ASSETS / "agents" / FILES[name])
        return [tool_map[t] for t in spec["tool_names"] if t in tool_map]

    def payload_for(name, related=None):
        agent = state["agents"][name]
        spec = parse_agent_md(ASSETS / "agents" / FILES[name])
        resolved_tools = resolve_tools(name)
        unknown = [t for t in spec["tool_names"] if t not in tool_map]
        if unknown:
            print(f"  [{name}] ignore non-MCP backticks: {unknown}")
        payload = {
            "agent_id": agent["agent_id"],
            "name": spec["name"],
            "display_name": spec["title"],
            "description": spec["role"],
            "business_description": spec["role"],
            "prompt": spec["prompt"],
            "model_ids": [model_id],
            "max_steps": MAX_STEPS[name],
            "enabled_tool_ids": resolved_tools, 
            "enabled_skill_ids": agent.get("skill_ids", []),
            "author": "maintgraph",
            "enabled": True,
            "is_main_agent": name == "maintgraph_orchestrator",
        }
        if related:
            payload["related_agents"] = related
        return payload

    def publish(agent_id, name):
        status, body = api("POST", f"/api/agent/{agent_id}/publish", token,
                           {"version_name": "v3.8.0", "release_note": NOTE % name}, timeout=300)
        print(f"publish({name}, id={agent_id}) -> {status} {body}")
        if status != 200 or not isinstance(body, dict):
            raise SystemExit(f"publish {name} failed")
        return int(body.get("version_no") or 2)

    for name in SUB_ORDER:
        agent = state["agents"][name]
        status, body = api("POST", "/api/agent/update", token, payload_for(name))
        print(f"update({name}, id={agent['agent_id']}) -> {status} {body}")
        if status not in (200, 201):
            raise SystemExit(f"update {name} failed: {body}")
        version = publish(agent["agent_id"], name)
        state["agents"][name]["version_no"] = version
        state["agents"][name]["tool_ids"] = resolve_tools(name)
        state["agents"][name]["max_steps"] = MAX_STEPS[name]
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    # orchestrator last: pin the freshly published sub-agent versions
    related = [{"agent_id": state["agents"][n]["agent_id"],
                "version_no": state["agents"][n]["version_no"]} for n in SUB_ORDER]
    orch = state["agents"]["maintgraph_orchestrator"]
    status, body = api("POST", "/api/agent/update", token, payload_for("maintgraph_orchestrator", related))
    print(f"update(orchestrator, id={orch['agent_id']}) -> {status} {body}")
    if status not in (200, 201):
        raise SystemExit(f"update orchestrator failed: {body}")
    version = publish(orch["agent_id"], "maintgraph_orchestrator")
    orch["version_no"] = version
    orch["related_agents"] = related
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== versions ===")
    for name in state["agents"]:
        print(name, state["agents"][name]["agent_id"], "v" + str(state["agents"][name]["version_no"]))


if __name__ == "__main__":
    main()
