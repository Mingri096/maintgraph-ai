#!/usr/bin/env python3
"""Create the Ollama model + maintgraph agents on the local Nexent platform.

Idempotent-ish: existing agents are reused; publishing only happens when the
state file has no recorded version for that agent.

Run:  .venv/Scripts/python.exe -X utf8 scripts/nexent_create_agents.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "deploy" / "nexent"
STATE = ASSETS / ".platform_state.json"

GW = "http://127.0.0.1:5013"
EMAIL = os.environ.get("NEXENT_EMAIL", "suadmin@nexent.com")
PASSWORD = os.environ.get("NEXENT_PASSWORD", "")

if not PASSWORD:
    sys.exit("请先设置环境变量 NEXENT_PASSWORD（本机 Nexent 演示账号口令，不写入仓库）")

MODEL_NAME = "qwen2.5:7b-instruct"
MODEL_DISPLAY = "Qwen2.5-7B Instruct (Ollama Local)"
MODEL_BASE_URL = "http://host.docker.internal:11434/v1"

SUB_AGENTS = [
    ("knowledge-agent.md", 6),
    ("diagnosis-agent.md", 10),
    ("maintenance-planner.md", 8),
    ("knowledge-curator.md", 8),
]
ORCH_AGENT = ("orchestrator.md", 12)


def api(method, path, token=None, body=None, timeout=180):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(GW + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            try:
                return resp.status, json.loads(raw)
            except json.JSONDecodeError:
                return resp.status, raw[:400]
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except json.JSONDecodeError:
            return exc.code, raw[:400]
    except Exception as exc:  # noqa: BLE001
        return 0, f"{type(exc).__name__}: {exc}"


def login():
    status, body = api("POST", "/api/user/signin", body={"email": EMAIL, "password": PASSWORD})
    if status != 200 or not isinstance(body, dict):
        raise SystemExit(f"login failed: {status} {body}")
    return body["data"]["session"]["access_token"]


def get_models(token):
    status, body = api("GET", "/api/model/list", token)
    if status != 200:
        return []
    data = body.get("data") if isinstance(body, dict) else None
    return data or []


def ensure_model(token):
    models = get_models(token)
    for model in models:
        if model.get("model_name") == MODEL_NAME:
            return int(model["model_id"]), model
    payload = {
        "model_factory": "OpenAI-API-Compatible",
        "model_name": MODEL_NAME,
        "model_type": "llm",
        "api_key": "ollama",
        "base_url": MODEL_BASE_URL,
        "display_name": MODEL_DISPLAY,
        "max_tokens": 4096,
        "timeout_seconds": 180,
        "context_window_tokens": 32768,
        "max_input_tokens": 28672,
        "max_output_tokens": 4096,
        "tokenizer_family": "qwen",
        "capacity_source": "explicit",
    }
    status, body = api("POST", "/api/model/create", token, payload)
    print("model/create ->", status, body)
    if status != 200:
        raise SystemExit("model create failed")
    models = get_models(token)
    for model in models:
        if model.get("model_name") == MODEL_NAME:
            return int(model["model_id"]), model
    raise SystemExit("model created but not found in list")


def parse_agent_md(path: Path):
    text = path.read_text(encoding="utf-8")
    head = re.search(r"^# Agent: (.+?)（(.+)）", text, re.M)
    if not head:
        raise SystemExit(f"bad header in {path}")
    title, slug = head.group(1).strip(), head.group(2).strip()
    role = re.search(r"\*\*角色\*\*：(.+)", text).group(1).strip()
    prompt = re.split(r"## 系统提示词[^\n]*\n", text, maxsplit=1)[1].strip()
    tools = set(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*)`", text))
    skill_line = ""
    for line in text.splitlines():
        if line.startswith("**使用的 Skill**"):
            skill_line = line
            break
    skills = set(re.findall(r"`([a-zA-Z0-9_-]+)`", skill_line))
    return {
        "title": title,
        "slug": slug,
        "name": slug.replace("-", "_"),
        "role": role,
        "prompt": prompt,
        "tool_names": sorted(tools),
        "skill_names": sorted(skills),
    }


def list_agents(token):
    status, body = api("GET", "/api/agent/list", token)
    if status != 200:
        return []
    if isinstance(body, dict):
        return body.get("data") or body.get("agents") or []
    return body or []


def find_agent(agents, name):
    for agent in agents:
        if agent.get("name") == name:
            return agent
    return None


def create_agent(token, spec, tool_ids, skill_ids, model_id, max_steps, extras=None):
    payload = {
        "name": spec["name"],
        "display_name": spec["title"],
        "description": spec["role"],
        "business_description": spec["role"],
        "prompt": spec["prompt"],
        "model_ids": [model_id],
        "max_steps": max_steps,
        "enabled_tool_ids": tool_ids,
        "enabled_skill_ids": skill_ids,
        "author": "maintgraph",
        "is_main_agent": False,
        "enabled": True,
    }
    if extras:
        payload.update(extras)
    status, body = api("POST", "/api/agent/update", token, payload)
    print(f"agent/update({spec['name']}) -> {status} {body if status != 200 else ''}")
    if status in (200, 201) and isinstance(body, dict) and body.get("agent_id"):
        return int(body["agent_id"])
    if status != 200:
        raise SystemExit(f"create agent {spec['name']} failed: {body}")
    raise SystemExit(f"create agent {spec['name']} unexpected response: {body}")


def publish_agent(token, agent_id, name):
    payload = {"version_name": "v1.0.0", "release_note": f"机维智链 {name} 初始化发布"}
    status, body = api("POST", f"/api/agent/{agent_id}/publish", token, payload, timeout=300)
    print(f"agent/publish({name}, id={agent_id}) -> {status} {body}")
    if status != 200 or not isinstance(body, dict):
        raise SystemExit(f"publish {name} failed")
    return int(body["version_no"])


def main():
    state = json.loads(STATE.read_text(encoding="utf-8"))
    if "skills" not in state or "tool_map" not in state:
        raise SystemExit("state file lacks skills/tool_map; run scripts/nexent_create_skills.py first")
    tool_map = state["tool_map"]
    skill_map = state["skills"]

    token = login()
    print("login ok")
    model_id, model = ensure_model(token)
    print("model ready:", model_id, model.get("model_name"), model.get("base_url"))

    agents = list_agents(token)
    state.setdefault("agents", {})

    def resolve(spec):
        # markdown backticks contain prose identifiers too; only keep real assets
        ids = [tool_map[t] for t in spec["tool_names"] if t in tool_map]
        sids = []
        for s in spec["skill_names"]:
            if s in skill_map:
                entry = skill_map[s]
                sids.append(int(entry["skill_id"]) if isinstance(entry, dict) else int(entry))
        unknown_s = [s for s in spec["skill_names"] if s not in skill_map]
        if unknown_s:
            raise SystemExit(f"{spec['name']}: unknown skills {unknown_s}")
        if not ids and spec["name"] != "maintgraph_orchestrator":
            raise SystemExit(f"{spec['name']}: no MCP tools matched in markdown")
        return ids, sids

    for filename, max_steps in SUB_AGENTS:
        spec = parse_agent_md(ASSETS / "agents" / filename)
        tool_ids, skill_ids = resolve(spec)
        existing = find_agent(agents, spec["name"])
        if existing and spec["name"] in state["agents"]:
            print(f"skip existing {spec['name']} id={existing['agent_id']} v{state['agents'][spec['name']].get('version_no')}")
            continue
        if existing:
            agent_id = int(existing["agent_id"])
            print(f"reuse existing draft {spec['name']} id={agent_id}")
        else:
            agent_id = create_agent(token, spec, tool_ids, skill_ids, model_id, max_steps)
            agents.append({"name": spec["name"], "agent_id": agent_id})
        version = publish_agent(token, agent_id, spec["name"])
        state["agents"][spec["name"]] = {
            "agent_id": agent_id,
            "version_no": version,
            "display_name": spec["title"],
            "max_steps": max_steps,
            "tool_ids": tool_ids,
            "skill_ids": skill_ids,
        }
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    # orchestrator last: pin published sub-agent versions
    filename, max_steps = ORCH_AGENT
    spec = parse_agent_md(ASSETS / "agents" / filename)
    tool_ids, skill_ids = resolve(spec)
    related = [
        {"agent_id": state["agents"][name]["agent_id"], "version_no": state["agents"][name]["version_no"]}
        for name in ("knowledge_agent", "diagnosis_agent", "maintenance_planner", "knowledge_curator")
    ]
    extras = {
        "is_main_agent": True,
        "related_agents": related,
        "greeting_message": "我是机维智链维修知识助手，可查询设备档案/手册证据、定位故障根因、起草维修工单或沉淀维修经验。请描述设备与故障现象。",
        "example_questions": [
            "CNC-01 主轴振动超标，可能原因和处理步骤？",
            "帮我查 CN-001 设备档案和保养计划",
            "主轴振动过大，请创建维修工单草稿",
            "维修记录：更换主轴轴承后振动恢复正常",
        ],
    }
    existing = find_agent(agents, spec["name"])
    if existing and spec["name"] in state["agents"]:
        print(f"skip existing orchestrator id={existing['agent_id']}")
    else:
        if existing:
            agent_id = int(existing["agent_id"])
            print(f"reuse existing orchestrator draft id={agent_id}")
            # related agents cannot be changed after publish in a meaningful way here; assume fresh
        else:
            agent_id = create_agent(token, spec, tool_ids, skill_ids, model_id, max_steps, extras)
        version = publish_agent(token, agent_id, spec["name"])
        state["agents"][spec["name"]] = {
            "agent_id": agent_id,
            "version_no": version,
            "display_name": spec["title"],
            "max_steps": max_steps,
            "tool_ids": tool_ids,
            "related_agents": related,
        }
        STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== final agent map ===")
    print(json.dumps(state["agents"], ensure_ascii=False, indent=2))
    agents = list_agents(token)
    print("\nplatform agents:")
    for agent in agents:
        print(" ", agent.get("agent_id"), agent.get("name"), agent.get("display_name"), agent.get("is_main_agent"))


if __name__ == "__main__":
    main()
