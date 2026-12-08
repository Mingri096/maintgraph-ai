import json, urllib.request, urllib.error, time
B="http://127.0.0.1:5013"
def call(method, path, body=None, token=None):
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(B+path, data=data, method=method, headers={"Content-Type":"application/json"})
    if token: req.add_header("Authorization","Bearer "+token)
    try: return json.loads(urllib.request.urlopen(req, timeout=60).read().decode())
    except urllib.error.HTTPError as e: print("ERR",path,e.code,e.read().decode()[:200]); return None
tok=call("POST","/api/user/signin",{"email":"suadmin@nexent.com","password":"Nexent@123"})["data"]["session"]["access_token"]
out={}
out["models"]=[{k:m.get(k) for k in ("model_id","model_name","display_name","model_type","base_url","context_window_tokens","max_output_tokens","temperature","top_p")} for m in call("GET","/api/model/list",token=tok)["data"] if m.get("model_type")=="llm"]
out["mcp"]=call("GET","/api/mcp/list",token=tok)
agents=call("GET","/api/agent/list",token=tok)
out["agents"]=agents
skills=call("GET","/api/skills",token=tok)
out["skills"]=[{k:s.get(k) for k in ("skill_id","name","description")} for s in (skills or {}).get("skills",[])]
tools=call("GET","/api/tool/list",token=tok)
tl=tools.get("data",tools) if isinstance(tools,dict) else tools
out["mcp_tools"]=[{k:t.get(k) for k in ("tool_id","name","source","usage")} for t in (tl or []) if t.get("source")=="mcp"]
json.dump(out, open("deploy/nexent/.platform_snapshot.json","w",encoding="utf-8"), ensure_ascii=False, indent=2)
print(json.dumps(out, ensure_ascii=False, indent=1)[:3500])
