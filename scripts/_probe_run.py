import sys, json, pathlib, collections

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import nexent_acceptance as na

qidx = 1
if "--q" in sys.argv:
    qidx = int(sys.argv[sys.argv.index("--q") + 1])

state = json.loads(na.STATE.read_text(encoding="utf-8"))
aid = state["agents"][na.ORCHESTRATOR]["agent_id"]
tok = na.login()
print("login ok; agent_id", aid, flush=True)
qid, query = na.QUERIES[qidx - 1]
print("QID", qid, "QUERY", query, flush=True)
conv_id, elapsed, answer, frames = na.run_query(tok, aid, qid, query)
print("CONV", conv_id, "ELAPSED", elapsed, "FRAMES", len(frames))
print("ANSWER_LEN", len(answer))
print("ANSWER:", answer[:3000])
tools = [f["data"].get("tool_name") for f in frames
         if f["data"].get("type") in {"tool", "tool-call"} and f["data"].get("tool_name")]
print("TOOLS", tools)
out = pathlib.Path(__file__).parent.parent / "deploy" / "nexent" / "evidence" / "platform" / "_probe_frames.json"
out.write_text(json.dumps(frames, ensure_ascii=False, indent=1), encoding="utf-8")
print("frames saved", out, flush=True)
print("TYPES", dict(collections.Counter(f["data"].get("type") for f in frames)))
for f in frames:
    d = f["data"]
    if d.get("type") in {"agentos_terminal", "execution_logs", "verification", "agentos_verification", "error"}:
        print("--", d.get("type"), json.dumps(d, ensure_ascii=False)[:300])
