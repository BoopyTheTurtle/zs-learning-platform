#!/usr/bin/env bash
# Prove closed mode (ADR-0009, SEC-21): no internal service can reach the internet, only `web`
# is published, and the AI network holds only the gateway. Needs Docker; builds the stack.
#   bash scripts/verify-closed-mode.sh             closed-mode checks
#   bash scripts/verify-closed-mode.sh --overlays  also check the dev and online overlays
set -uo pipefail
export MSYS_NO_PATHCONV=1   # keep Git Bash from rewriting /dev/tcp and container paths
cd "$(dirname "$0")/.."

fail=0
ok()   { echo "  ok    $*"; }
bad()  { echo "  FAIL  $*"; fail=1; }
warn() { echo "  warn  $*"; }

PROBE='import socket
try:
    socket.create_connection(("1.1.1.1", 443), timeout=4)
    print("REACHED")
except OSError as e:
    print("BLOCKED " + type(e).__name__)'
DNS='import socket
try:
    socket.getaddrinfo("example.com", 443)
    print("RESOLVED")
except OSError as e:
    print("BLOCKED " + type(e).__name__)'

up()   { docker compose "$@" up -d --build >/dev/null 2>&1; }

# A clean start without `down -v`: that flag also deletes the `ollama` volume, which holds
# model weights that are pulled once, online, and take gigabytes. Only the data volumes go.
fresh() {
  docker compose down >/dev/null 2>&1
  docker volume rm -f zs_pgdata zs_knowledge_blobs >/dev/null 2>&1
}

wait_web() {
  for _ in $(seq 1 60); do
    [ "$(curl -s -o /dev/null -w '%{http_code}' localhost:5173/api/core/health)" = "200" ] && return 0
    sleep 2
  done
  return 1
}

probe_py() {  # service, label: outbound connect and DNS must both be blocked
  local svc=$1 out
  out=$(docker compose exec -T "$svc" python -c "$PROBE" 2>&1 | tail -1)
  case "$out" in BLOCKED*) ok "$svc cannot open an outbound connection ($out)";; *) bad "$svc outbound: $out";; esac
  out=$(docker compose exec -T "$svc" python -c "$DNS" 2>&1 | tail -1)
  case "$out" in BLOCKED*) ok "$svc cannot resolve external names";; *) bad "$svc DNS: $out";; esac
}

probe_postgres() {
  if docker compose exec -T postgres bash -c 'timeout 4 bash -c "exec 3<>/dev/tcp/1.1.1.1/443"' >/dev/null 2>&1; then
    bad "postgres reached the internet"
  else
    ok "postgres cannot open an outbound connection"
  fi
}

closed_checks() {
  echo "== isolation probes"
  for svc in core knowledge ai-gateway; do probe_py "$svc"; done
  probe_postgres

  echo "== network topology"
  for net in app ai data; do
    [ "$(docker network inspect "zs_$net" --format '{{.Internal}}')" = "true" ] && ok "network $net is internal" || bad "network $net is not internal"
  done
  members() { docker network inspect "zs_$1" --format '{{range .Containers}}{{.Name}} {{end}}' | tr ' ' '\n' | sed 's/^zs-//; s/-1$//' | sort | grep . | tr '\n' ' '; }
  [ "$(members edge)" = "web " ] && ok "edge holds only: $(members edge)" || bad "edge holds: $(members edge)"
  ai_members=$(members ai)
  case "$ai_members" in "ai-gateway "|"ai-gateway ollama ") ok "ai holds only: $ai_members";; *) bad "ai holds: $ai_members";; esac
  data_members=$(members data)
  [ "$data_members" = "core knowledge postgres " ] && ok "data holds only: $data_members" || bad "data holds: $data_members"

  echo "== published ports"
  published=$(docker ps --filter "label=com.docker.compose.project=zs" --format '{{.Label "com.docker.compose.service"}} {{.Ports}}' | grep -- '->' | awk '{print $1}' | sort -u | tr '\n' ' ')
  [ "$published" = "web " ] && ok "only $published publishes ports" || bad "published: $published"
  for port in 8001 8002 8003 5432; do
    if curl -s -m 2 -o /dev/null "localhost:$port"; then bad "host port $port answers"; else ok "host port $port is closed"; fi
  done

  echo "== web status page reaches every service through its proxy"
  for path in core knowledge gateway; do
    code=$(curl -s -o /dev/null -w '%{http_code}' "localhost:5173/api/$path/health")
    [ "$code" = "200" ] && ok "/api/$path/health -> 200" || bad "/api/$path/health -> $code"
  done

  echo "== web is a static server with the built bundle, nothing more (SEC-21)"
  index=$(curl -s localhost:5173/)
  case "$index" in
    *'src="/assets/'*) ok "SEC-21 index page serves the built bundle";;
    *) bad "SEC-21 index page is not the built bundle";;
  esac
  code=$(curl -s -o /dev/null -w '%{http_code}' localhost:5173/no/such/page)
  [ "$code" = "200" ] && [ "$(curl -s localhost:5173/no/such/page)" = "$index" ] \
    && ok "SEC-21 unknown app path returns the index page" || bad "SEC-21 unknown app path -> $code, not the index page"
  uid=$(docker compose exec -T web stat -c %u /proc/1 2>/dev/null | tr -d '\r')
  [ -n "$uid" ] && [ "$uid" != "0" ] && ok "SEC-21 web process runs as a non-root user (uid $uid)" || bad "SEC-21 web process uid: ${uid:-unknown}"
  found=$(docker compose exec -T web find / -xdev -type d -name node_modules 2>/dev/null | tr -d '\r' | grep -c .)
  [ "$found" = "0" ] && ok "SEC-21 web image holds no node_modules" || bad "SEC-21 web image holds $found node_modules directories"
}

echo "== control: a container on the default network CAN reach the internet"
control=$(docker run --rm python:3.11-slim python -c "$PROBE" 2>&1 | tail -1)
[ "$control" = "REACHED" ] && ok "control reached the internet, so the probes mean something" || warn "control: $control (host offline? blocked results above would prove nothing)"

echo "== start the closed-mode stack (base compose file only)"
fresh
up || { bad "stack failed to build or start"; exit 1; }
wait_web && ok "web answers on 5173" || { bad "web did not come up"; exit 1; }
closed_checks

if [ "${1:-}" = "--overlays" ]; then
  echo "== dev overlay publishes service ports"
  up -f docker-compose.yml -f docker-compose.dev.yml
  sleep 8
  for port in 8001 8002 8003; do
    [ "$(curl -s -o /dev/null -w '%{http_code}' "localhost:$port/health")" = "200" ] && ok "dev overlay: :$port/health -> 200" || bad "dev overlay: :$port not reachable"
  done
  echo "== online overlay gives the gateway outbound access"
  docker compose down >/dev/null 2>&1
  up -f docker-compose.yml -f docker-compose.online.yml
  sleep 8
  out=$(docker compose exec -T ai-gateway python -c "$PROBE" 2>&1 | tail -1)
  [ "$out" = "REACHED" ] && ok "online overlay: gateway reaches the internet" || warn "online overlay: gateway $out (host offline?)"
  echo "== back to closed mode"
  docker compose down >/dev/null 2>&1
  up && wait_web && closed_checks
fi

fresh
echo
[ "$fail" = "0" ] && echo "CLOSED MODE VERIFIED" || echo "CLOSED MODE CHECKS FAILED"
exit "$fail"
