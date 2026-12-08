"""Pre-seed Nexent deploy/env/.env with secrets that deploy.sh would otherwise
generate via openssl/sed (unavailable/incompatible in the Windows niu-bash).

Also pins ROOT_DIR to a Windows-style path so Docker Desktop can bind-mount it.
Idempotent: only fills keys that are currently empty.
"""
import base64
import os
import secrets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NEXENT = os.path.join(os.path.dirname(ROOT), "nexent")
ENV = os.path.join(NEXENT, "deploy", "env", ".env")
ROOT_DIR = "C:/Users/mingr/nexent-data"

WANT = {
    "ROOT_DIR": ROOT_DIR,
    "MINIO_ACCESS_KEY": secrets.token_hex(6)[:12],
    "MINIO_SECRET_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
    "JWT_SECRET": base64.b64encode(secrets.token_bytes(32)).decode(),
}

with open(ENV, "r", encoding="utf-8", newline="") as f:
    lines = f.read().splitlines()

out = []
seen = set()
for line in lines:
    stripped = line.strip()
    if stripped and not stripped.startswith("#") and "=" in stripped:
        key = stripped.split("=", 1)[0].strip()
        if key in WANT:
            out.append('%s="%s"' % (key, WANT[key]))
            seen.add(key)
            continue
    out.append(line)
for key, val in WANT.items():
    if key not in seen:
        out.append('%s="%s"' % (key, val))

with open(ENV, "w", encoding="utf-8", newline="\n") as f:
    f.write("\n".join(out) + "\n")

print("seeded:", ", ".join("%s=%s" % (k, ("<set>" if k in WANT else "")) for k in WANT))
print("env:", ENV)
