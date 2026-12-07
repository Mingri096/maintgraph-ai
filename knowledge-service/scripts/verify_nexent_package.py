"""离线校验 Nexent 部署资产包（无需 Nexent / Docker）。

检查项：
1. 5 个 Agent 提示词存在、含系统提示词段落、工具引用均在 MCP 服务实际暴露的工具集合内；
2. 5 个 Skill 均有 SKILL.md，front matter 含 name/description/tools，name 与目录名一致，工具引用合法；
3. MCP 配置文件为合法 JSON，SSE 地址以 /sse 结尾；
4. deploy/docker-compose.nexent.yml 含 knowledge-service / mcp-server 两个服务并映射 8000/8765；
5. acceptance.md 验收条数 ≥ 8；
6. 若存在 exports/knowledge_base.jsonl，与 manifest 的 chunk 计数一致。

运行：../.venv/Scripts/python.exe -X utf8 scripts/verify_nexent_package.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NEXENT = REPO / "deploy" / "nexent"
AGENTS = NEXENT / "agents"
SKILLS = NEXENT / "skills"
MCP_CFG = NEXENT / "mcp"
COMPOSE = REPO / "deploy" / "docker-compose.nexent.yml"
EXPORT_DIR = REPO / "exports"

REQUIRED_AGENTS = {
    "orchestrator.md", "knowledge-agent.md", "diagnosis-agent.md",
    "maintenance-planner.md", "knowledge-curator.md",
}
REQUIRED_SKILLS = {
    "asset-ingestion", "equipment-fault-triage", "maintenance-plan-draft",
    "repair-feedback-curation", "knowledge-quality-audit",
}
READ_WRITE_TOOLS = {
    "create_work_order_draft", "submit_repair_feedback", "propose_knowledge_update",
}

problems: list[str] = []


def fail(msg: str) -> None:
    problems.append(msg)
    print(f"[FAIL] {msg}")


def ok(msg: str) -> None:
    print(f"[OK] {msg}")


def tool_catalog() -> set[str]:
    text = (REPO / "mcp-server" / "server.py").read_text(encoding="utf-8")
    return set(re.findall(r"^def ([a-z_]+)\(", text, flags=re.M))


def front_matter(text: str) -> dict[str, str] | None:
    m = re.match(r"---\n(.*?)\n---", text, flags=re.S)
    if not m:
        return None
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def check_agents(tools: set[str]) -> None:
    files = {p.name for p in AGENTS.glob("*.md")}
    if files != REQUIRED_AGENTS:
        fail(f"agents 文件集合不符：{sorted(files)}")
    else:
        ok(f"agents 数量 5：{sorted(files)}")
    for path in sorted(AGENTS.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if "系统提示词" not in text:
            fail(f"{path.name} 缺少「系统提示词」段落")
        refs = set(re.findall(r"`([a-z_]+)`", text)) & tools
        if not refs:
            fail(f"{path.name} 未引用任何 MCP 工具名")
        missing = (set(re.findall(r"`([a-z_]+)`", text)) - tools) & {
            "get_equipment_profile", "search_manual_evidence", "search_repair_cases",
            "query_equipment_graph", "create_work_order_draft", "submit_repair_feedback",
            "propose_knowledge_update",
        }
        if missing:
            fail(f"{path.name} 引用了服务端不存在的工具：{sorted(missing)}")
    ok("agents 工具引用均在 MCP 工具目录内")


def check_skills(tools: set[str]) -> set[str]:
    dirs = {p.name for p in SKILLS.iterdir() if p.is_dir()}
    if dirs != REQUIRED_SKILLS:
        fail(f"skills 目录不符：{sorted(dirs)}")
    else:
        ok(f"skills 数量 5：{sorted(dirs)}")
    used: set[str] = set()
    for name in sorted(REQUIRED_SKILLS):
        path = SKILLS / name / "SKILL.md"
        if not path.exists():
            fail(f"缺少 {path.relative_to(REPO)}")
            continue
        text = path.read_text(encoding="utf-8")
        fm = front_matter(text)
        if not fm:
            fail(f"{name}/SKILL.md front matter 缺失")
            continue
        if fm.get("name") != name:
            fail(f"{name}/SKILL.md name 字段 {fm.get('name')!r} 与目录不一致")
        if not fm.get("description"):
            fail(f"{name}/SKILL.md description 为空")
        refs = {t.strip("[] ") for t in fm.get("tools", "").strip("[]").split(",") if t.strip()}
        illegal = refs - tools
        if illegal:
            fail(f"{name} 工具引用非法：{sorted(illegal)}")
        used |= refs
        body_lines = len([ln for ln in text.splitlines() if ln.strip()])
        if body_lines < 25:
            fail(f"{name}/SKILL.md 正文过短（{body_lines} 行），不足以作为技能说明")
    ok(f"skills front matter 合法，覆盖工具 {len(used)}/7")
    return used


def check_mcp_config() -> None:
    for path in sorted(MCP_CFG.glob("*.json")):
        cfg = json.loads(path.read_text(encoding="utf-8"))
        servers = cfg.get("mcpServers") or {}
        if not servers:
            fail(f"{path.name} 缺少 mcpServers")
            continue
        for srv in servers.values():
            stype = srv.get("type")
            if stype == "sse" and not str(srv.get("url", "")).endswith("/sse"):
                fail(f"{path.name} SSE url 未以 /sse 结尾：{srv.get('url')}")
            if stype == "stdio" and not srv.get("command"):
                fail(f"{path.name} stdio 缺少 command")
        ok(f"{path.name} 合法（{len(servers)} 个服务）")


def check_compose() -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    for token in ("knowledge-service:", "mcp-server:", "8000:8000", "8765:8765",
                  "MAINTGRAPH_API", "MCP_TRANSPORT: sse"):
        if token not in text:
            fail(f"compose 缺少片段 {token!r}")
    ok("docker-compose.nexent.yml 关键片段齐全")


def check_acceptance() -> None:
    text = (NEXENT / "acceptance.md").read_text(encoding="utf-8")
    n = len(re.findall(r"^\|\s*(\d+)\s*\|", text, flags=re.M))
    if n < 8:
        fail(f"acceptance.md 验收条数 {n} < 8")
    else:
        ok(f"acceptance.md 验收条数 {n}")


def check_export() -> None:
    jsonl = EXPORT_DIR / "knowledge_base.jsonl"
    manifest = EXPORT_DIR / "knowledge_base.manifest.json"
    if not jsonl.exists():
        print("[SKIP] 未找到 exports/knowledge_base.jsonl（先运行 scripts/export_kb.py）")
        return
    if not manifest.exists():
        fail("存在 JSONL 但缺少 manifest")
        return
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    lines = sum(1 for ln in jsonl.read_text(encoding="utf-8").splitlines() if ln.strip())
    declared = meta["counts"]["chunks"]
    if lines != declared:
        fail(f"JSONL {lines} 行 ≠ manifest {declared} chunks")
    else:
        ok(f"导出文件一致：{lines} chunks / {meta['counts']['documents']} docs")


def main() -> int:
    if not NEXENT.exists():
        fail(f"缺少目录 {NEXENT}")
        return 1
    tools = tool_catalog()
    print(f"MCP 工具目录（server.py）：{sorted(tools)}\n")
    check_agents(tools)
    check_skills(tools)
    check_mcp_config()
    check_compose()
    check_acceptance()
    check_export()
    print()
    if problems:
        print(f"FAILED {len(problems)} 项")
        return 1
    print("PASS：Nexent 部署资产包离线校验通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
