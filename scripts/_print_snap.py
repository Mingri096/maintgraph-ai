import json
d=json.load(open("deploy/nexent/.platform_snapshot.json",encoding="utf-8"))
print("MODELS:", [(m["model_id"],m["model_name"],m["context_window_tokens"],m["max_output_tokens"]) for m in d["models"]])
print("AGENTS:")
for a in d["agents"]: print(" ", a["agent_id"], a["name"], a["display_name"], "v", a["current_version_no"], "main" if a.get("is_main_agent") else "")
print("SKILLS:")
for s in d["skills"]: print(" ", s["skill_id"], s["name"])
print("MCP TOOLS:")
for t in d["mcp_tools"]: print(" ", t["tool_id"], t["name"], t["usage"])
