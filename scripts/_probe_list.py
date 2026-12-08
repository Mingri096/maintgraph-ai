import json, pathlib, sys, urllib.request, urllib.error

GW = "http://127.0.0.1:5013"

def req(method, path, token=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(GW + path, data=data, method=method)
    r.add_header("Content-Type", "application/json")
    if token:
        r.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(r, timeout=60) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()

s, raw = req("POST", "/api/user/signin", body={"email": "suadmin@nexent.com", "password": "Nexent@123"})
tok = json.loads(raw)["data"]["session"]["access_token"]
print("login", s)
s, raw = req("GET", "/api/agent/list", tok)
print("agent/list", s)
if s == 200:
    data = json.loads(raw)["data"]
    items = data if isinstance(data, list) else data.get("agent_list") or data.get("agents") or []
    for a in items:
        if isinstance(a, dict) and a.get("agent_id") and a.get("source") != "system":
            print(" ", a.get("agent_id"), a.get("name"), "ver", a.get("version_no"), "main", a.get("is_main_agent"))
else:
    print(raw[:300])
s, raw = req("GET", "/api/mcp/list", tok)
print("mcp/list", s, raw[:200])
s, raw = req("GET", "/api/skills", tok)
print("skills", s, raw[:200])
