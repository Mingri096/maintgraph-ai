import json, urllib.request, urllib.error
B="http://127.0.0.1:5013"
def call(method, path, body=None, token=None):
    data=json.dumps(body).encode() if body is not None else None
    req=urllib.request.Request(B+path, data=data, method=method, headers={"Content-Type":"application/json"})
    if token: req.add_header("Authorization","Bearer "+token)
    try: return json.loads(urllib.request.urlopen(req, timeout=30).read().decode())
    except urllib.error.HTTPError as e:
        print("ERR", method,path,e.code,e.read().decode()[:400]); return None
tok=call("POST","/api/user/signin",{"email":"suadmin@nexent.com","password":"Nexent@123"})["data"]["session"]["access_token"]
body={"context_window_tokens":32768,"max_input_tokens":24576,"max_output_tokens":4096,"default_output_reserve_tokens":1024,"capacity_source":"explicit"}
from urllib.parse import quote
r=call("POST","/api/model/update?display_name="+quote("Qwen2.5-7B Instruct (Ollama Local)"),body,tok)
print(r)
r=call("GET","/api/model/list",token=tok)
for m in r["data"]:
    if m.get("model_type")=="llm": print({k:m.get(k) for k in ("model_id","context_window_tokens","max_input_tokens","max_output_tokens","default_output_reserve_tokens","capacity_source")})
