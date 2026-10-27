#!/usr/bin/env bash
# Prove the gateway serves a local model with no network (ticket 03, PRN-04, SEC-09, SEC-10).
# Needs the models pulled (scripts/pull-models.sh) and GATEWAY_PROVIDER=openai_compatible in .env.
# Usage: bash scripts/gateway-smoke.sh [extra compose -f flags, e.g. -f docker-compose.gpu.yml]
set -uo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."

compose=(docker compose -f docker-compose.yml "$@" --profile local-llm)
"${compose[@]}" up -d --build >/dev/null 2>&1 || { echo "stack failed to start"; exit 1; }
for _ in $(seq 1 60); do
  [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:5173/api/gateway/health)" = "200" ] && break
  sleep 2
done

echo "== calls from the core container (a service principal) to the gateway, then the local runtime"
"${compose[@]}" exec -T core uv run --no-dev python - < scripts/gateway_smoke.py
rc=$?

echo "== audit records (prompt text must not appear)"
logs=$("${compose[@]}" logs --no-log-prefix ai-gateway 2>&1 | grep '"event": "ai_request"' || true)
if [ -z "$logs" ]; then
  echo "  FAIL  no audit records found"; rc=1
else
  echo "$logs" | tail -3 | python -c "
import json, sys
for line in sys.stdin:
    r = json.loads(line)
    print('  ', {k: r[k] for k in ('caller','kind','model','config_version','classification','prompt_tokens','completion_tokens','latency_ms')})"
  if echo "$logs" | grep -q -i "žņaugs\|Atbildi"; then echo "  FAIL  prompt text leaked into the audit log"; rc=1; else echo "  ok    no prompt text in the audit log"; fi
fi
exit $rc
