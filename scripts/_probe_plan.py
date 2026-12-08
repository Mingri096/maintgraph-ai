import json, sys, time, collections, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
import nexent_acceptance as na
qidx = int(sys.argv[sys.argv.index("--q") + 1]) if "--q" in sys.argv else 2
state = json.loads(na.STATE.read_text(encoding="utf-8"))
aid = state["agents"][na.ORCHESTRATOR]["agent_id"]
tok = na.login()
qid, query = na.QUERIES[qidx - 1]
conv_id = na.create_conversation(tok, f"plan-{qid}")
body = {"query": query, "conversation_id": conv_id, "agent_id": aid, "history": [],
        "is_debug": False, "enable_plan": True}
import urllib.request
req = urllib.request.Request(na.GW + "/api/agent/run", data=json.dumps(body).encode("utf-8"), method="POST")
req.add_header("Content-Type", "application/json"); req.add_header("Authorization", "Bearer " + tok)
req.add_header("Accept", "text/event-stream")
t0 = time.time()
with urllib.request.urlopen(req, timeout=600) as resp:
    frames = na.collect_frames(resp)
ans = na.extract_answer(frames)
print("ELAPSED", round(time.time()-t0,1), "FRAMES", len(frames), "LEN", len(ans))
print("ANSWER:", ans[:2500])
tools=[f["data"].get("tool_name") for f in frames if f["data"].get("type") in {"tool","tool-call"} and f["data"].get("tool_name")]
print("TOOLS", tools)
print("TYPES", dict(collections.Counter(f["data"].get("type") for f in frames)))
pathlib.Path("deploy/nexent/evidence/platform/_probe_plan.json").write_text(json.dumps(frames, ensure_ascii=False, indent=1), encoding="utf-8")
