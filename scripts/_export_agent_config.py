#!/usr/bin/env python3
"""导出 Nexent 平台智能体/技能/工具配置，生成初赛材料《智能体配置说明》的 JSON 附件。

数据来源：
- deploy/nexent/.platform_state.json（agent_id/version/max_steps/skill_ids）
- deploy/nexent/agents/*.md（角色、工具白名单、技能）
- deploy/nexent/.tool_ids.json（工具名 → 平台 tool_id）
- deploy/nexent/skills/*/SKILL.md（技能说明）

输出：docs/submission/agent_config_export.json
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "deploy" / "nexent"
OUT = ROOT / "docs" / "submission" / "agent_config_export.json"

FILES = {
    "knowledge_agent": "knowledge-agent.md",
    "diagnosis_agent": "diagnosis-agent.md",
    "maintenance_planner": "maintenance-planner.md",
    "knowledge_curator": "knowledge-curator.md",
    "maintgraph_orchestrator": "orchestrator.md",
}
SKILL_IDS = {
    "asset-ingestion": 7,
    "equipment-fault-triage": 8,
    "knowledge-quality-audit": 9,
    "maintenance-plan-draft": 10,
    "repair-feedback-curation": 11,
}

TOOL_META = {
    "get_equipment_profile": ("只读", "查询设备档案（参数、部件、保养要点）"),
    "search_manual_evidence": ("只读", "四通道融合检索手册/证据片段，返回 locator（页码/小节/行号）"),
    "search_repair_cases": ("只读", "检索历史维修案例（全部为 synthetic 合成案例）"),
    "query_equipment_graph": ("只读", "查询设备知识图谱 2 跳邻域（实体/关系）"),
    "list_work_orders": ("只读", "列出全部工单（draft/approved），反馈场景先查再写"),
    "audit_knowledge_coverage": ("只读", "知识库覆盖度审计：文档/分块/图谱/案例 + P0-P2 缺口"),
    "create_work_order_draft": ("受控写", "从诊断报告生成工单草稿（仅 draft，需人工审批）"),
    "submit_repair_feedback": ("受控写", "提交维修反馈 → 待审知识变更（不直接改正式区）"),
    "propose_knowledge_update": ("受控写", "提交知识更新提案 → pending 队列，人工审核后发布"),
    "run_diagnosis": ("受控写", "运行一次故障诊断，生成 RUN-xxxxxxxx 供开单引用"),
}


def parse_agent_md(path: Path):
    text = path.read_text(encoding="utf-8")
    title = role = skills = ""
    tool_names: list[str] = []
    collecting = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# Agent:"):
            title = s.split("：", 1)[-1].split("（")[0].strip()
        elif s.startswith("**角色**"):
            role = re.sub(r"^\*\*角色\*\*[：:]\s*", "", s).strip()
        elif "MCP 工具白名单" in s:
            collecting = True
            tool_names.extend(re.findall(r"`([a-z_]+)`", s))
        elif collecting:
            if not s or s.startswith("---") or s.startswith("**使用的 Skill") or s.startswith("##"):
                collecting = False
                if s.startswith("**使用的 Skill"):
                    skills = re.sub(r"^\*\*使用的 Skill\*\*[：:]\s*", "", s).strip()
            else:
                tool_names.extend(re.findall(r"`([a-z_]+)`", s))
        elif s.startswith("**使用的 Skill**"):
            skills = re.sub(r"^\*\*使用的 Skill\*\*[：:]\s*", "", s).strip()
    tool_names = [t for t in tool_names if t in TOOL_META]
    return title, role, tool_names, skills


def main():
    state = json.loads((ASSETS / ".platform_state.json").read_text(encoding="utf-8"))
    tool_ids = json.loads((ASSETS / ".tool_ids.json").read_text(encoding="utf-8"))
    name_to_id = {k: v for k, v in tool_ids.items() if k in TOOL_META}
    id_to_name = {v: k for k, v in name_to_id.items()}

    agents = []
    for name, agent in state["agents"].items():
        title, role, tool_names_from_md, skills_line = parse_agent_md(ASSETS / "agents" / FILES[name])
        tool_names = tool_names_from_md or [id_to_name[i] for i in agent.get("tool_ids", []) if i in id_to_name]
        agents.append({
            "agent_id": agent["agent_id"],
            "name": name,
            "display_name": agent.get("display_name") or title,
            "role": role,
            "is_main_agent": name == "maintgraph_orchestrator",
            "model_ids": [1],
            "max_steps": agent.get("max_steps", 20),
            "published_version_no": agent.get("version_no"),
            "release_version_name": "v3.8.0（planning 模式纪律 + 场景路由/副作用纪律）",
            "skill_ids": agent.get("skill_ids", []),
            "skills": ([s.strip().strip("`") for s in re.split(r"[、,]", skills_line.strip().strip("`")) if s.strip() and s.strip() != "无"]),
            "enabled_tools": [
                {"tool_name": t, "tool_id": name_to_id.get(t), "access": TOOL_META[t][0], "purpose": TOOL_META[t][1]}
                for t in tool_names
            ],
            "related_agents": agent.get("related_agents", []),
        })

    skills = []
    for skill_name, sid in SKILL_IDS.items():
        d = ASSETS / "skills" / skill_name / "SKILL.md"
        first = ""
        for line in d.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("# "):
                first = line.strip()[2:]
                break
        skills.append({"skill_id": sid, "name": skill_name, "title": first,
                       "content_file": f"deploy/nexent/skills/{skill_name}/SKILL.md"})

    export = {
        "exported_at": "2026-12-15",
        "export_tool": "scripts/_export_agent_config.py",
        "platform": {
            "nexent_version": "v2.9.1",
            "web": "http://localhost:3000",
            "gateway": "http://127.0.0.1:5013",
            "super_admin": "suadmin@nexent.com（Nexent 默认账号，生产环境必须修改）",
            "model": {
                "model_id": 1,
                "model_name": "Qwen2.5-7B Instruct (Ollama Local)",
                "model_factory": "OpenAI-API-Compatible",
                "base_url": "http://host.docker.internal:11434/v1",
                "api_key": "ollama（本地占位）",
                "context_window_tokens": 32768,
                "max_input_tokens": 24576,
                "max_output_tokens": 4096,
                "default_output_reserve_tokens": 1024,
            },
            "mcp": {
                "mcp_id": 1,
                "name": "maintgraph-ai",
                "transport": "SSE",
                "server_url": "http://host.docker.internal:8765/sse",
                "source": "local",
                "enabled": True,
                "tool_count": len(name_to_id),
            },
            "run_mode": {
                "chat_mode": "planning",
                "enable_plan": True,
                "note": "POST /api/agent/run 时必须带 enable_plan=true，否则默认 execution 模式下模型会写 Python 探针猜参数。",
            },
        },
        "tool_id_map": name_to_id,
        "tools": [
            {"tool_id": v, "tool_name": k, "access": TOOL_META[k][0], "purpose": TOOL_META[k][1]}
            for k, v in sorted(name_to_id.items(), key=lambda kv: kv[1])
        ],
        "agents": agents,
        "skills": skills,
        "notes": [
            "tool_id 以本机 2026-12-09 平台实测为准：69-75 为首批 7 个工具，77-79 为验收调优阶段新增 3 个工具；76 为平台内置测试残留（local_test_tool_name），未绑定任何 Agent。",
            "Agent 提示词正文以 deploy/nexent/agents/*.md 为唯一源文件，平台内固化文本由 scripts/nexent_update_agents.py 发布。",
            ".platform_state.json 中 tool_ids 为最近一次发布会话记录，可能滞后于提示词白名单；以 agent md 白名单为准。",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(export, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"written: {OUT}")
    print(f"agents={len(agents)} tools={len(name_to_id)} skills={len(skills)}")


if __name__ == "__main__":
    main()
