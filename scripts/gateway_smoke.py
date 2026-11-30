"""Runs inside the core container: exercises the gateway as a service principal.

Usage (see scripts/gateway-smoke.sh): docker compose exec -T core python - < scripts/gateway_smoke.py
"""

import json
import os
import time
import urllib.error
import urllib.request

import jwt

GATEWAY = os.environ.get("GATEWAY_URL", "http://ai-gateway:8003")
NOW = int(time.time())
TOKEN = jwt.encode(
    {"sub": "service:core", "roles": ["service"], "iat": NOW, "exp": NOW + 300},
    os.environ["JWT_SECRET"],
    algorithm="HS256",
)
failures = []


def call(method, path, body=None, classification=None, token=TOKEN):
    request = urllib.request.Request(
        GATEWAY + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
    )
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    if classification:
        request.add_header("X-Data-Classification", classification)
    started = time.time()
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return response.status, json.load(response), time.time() - started
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read() or b"{}"), time.time() - started


def check(name, condition, detail=""):
    print(("  ok    " if condition else "  FAIL  ") + name + (f"  [{detail}]" if detail else ""))
    if not condition:
        failures.append(name)


status, models, _ = call("GET", "/v1/models")
check("models endpoint answers", status == 200, json.dumps(models))

status, reply, seconds = call(
    "POST",
    "/v1/chat/completions",
    {"messages": [{"role": "user", "content": "Atbildi vienā īsā teikumā latviešu valodā: kas ir žņaugs?"}], "max_tokens": 60},
    classification="public",
)
text = reply.get("choices", [{}])[0].get("message", {}).get("content", "") if status == 200 else str(reply)
check("chat returns a completion", status == 200 and bool(text.strip()), f"{seconds:.1f}s")
print("        reply:", text.strip().replace("\n", " ")[:200])

status, emb, seconds = call(
    "POST", "/v1/embeddings", {"input": ["žņaugs", "tourniquet"]}, classification="public"
)
vectors = [d["embedding"] for d in emb.get("data", [])] if status == 200 else []
check("embeddings return two vectors", len(vectors) == 2, f"dim={len(vectors[0]) if vectors else 0}, {seconds:.1f}s")

status, _, _ = call("POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}], "max_tokens": 10**6}, classification="public")
check("a request above the token limit is refused (400)", status == 400, f"got {status}")

LEARNER = jwt.encode(
    {"sub": "user:smoke-learner", "roles": ["learner"], "iat": NOW, "exp": NOW + 300},
    os.environ["JWT_SECRET"],
    algorithm="HS256",
)
status, _, _ = call("GET", "/v1/models", token=LEARNER)
check("a person's token is refused (403)", status == 403, f"got {status}")

status, _, _ = call("POST", "/v1/chat/completions", {"messages": [{"role": "user", "content": "x"}]}, token=None)
check("a request without a token is refused (401)", status == 401, f"got {status}")

print("\nSMOKE " + ("FAILED: " + ", ".join(failures) if failures else "PASSED"))
raise SystemExit(1 if failures else 0)
