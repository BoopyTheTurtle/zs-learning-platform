# ADR-0009: Closed mode: network zones enforce "nothing goes out"

Status: accepted, 2026-10-26

## Context

The customer requires processing on military servers. A setting that says "do not call the internet" fails the first time someone misconfigures it. The network must enforce the rule.

## Decision

Compose defines four networks.

| Network | Internal | Members |
|---|---|---|
| `edge` | no | `web` only; the browser reaches the platform here |
| `app` | yes | `web`, `core`, `knowledge`, `ai-gateway` |
| `ai` | yes | `ai-gateway`, model runtime |
| `data` | yes | `core`, `knowledge`, Postgres, object store |

Only `web` can publish ports to the host. It is a static web server (nginx or equivalent) that serves the built bundle, proxies API calls to `core` and `knowledge` over `app`, and forwards the gateway's health check alone. The server is replaceable: its configuration sits in `web/nginx/`, and any static server with reverse proxy support serves the same bundle and routes. The model runtime sits on `ai` and answers the gateway alone. A development override (`docker-compose.dev.yml`) publishes service ports for debugging. An online override (`docker-compose.online.yml`) adds outbound access to the gateway; closed mode never loads either.

## Consequences

- The Wi-Fi-off demo is real: `scripts/verify-closed-mode.sh` proves it. It shows blocked outbound connections and DNS from `core`, `knowledge`, `ai-gateway`, and Postgres, checks the network membership and published ports, and runs a positive control so a blocked result means something (SEC-21).
- Known gap: `web` sits on `edge`, which must stay non-internal so the browser can reach it, so the `web` container itself has outbound access. It holds the static server and the bundle only, runs as a non-root user, and the script checks both (SEC-21). In production the host firewall denies it any egress. The AI and data paths do not touch `web`.
- Pulling model weights, pulling images, and building need a one-time online step before closed mode starts. For a Wi-Fi-off demo, run `docker compose build` online first, then `docker compose up --no-build`.
- Service docs (`/docs`) are unreachable from the host unless the dev override loads.
- Production zones (gateway, app, AI, data, monitoring, mTLS) extend this design; this ADR covers the compose-level slice.
