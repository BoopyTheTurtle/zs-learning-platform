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

Only `web` can publish ports to the host, and it proxies API calls to `core` and `knowledge` over `app`. The model runtime sits on `ai` and answers the gateway alone. A development override (`docker-compose.dev.yml`) publishes service ports for debugging. An online override (`docker-compose.online.yml`) adds outbound access to the gateway; closed mode never loads either.

## Consequences

- The Wi-Fi-off demo is real: a blocked outbound request from the AI container proves it (SEC-21).
- Pulling model weights needs a one-time online step before closed mode starts.
- Service docs (`/docs`) are unreachable from the host unless the dev override loads.
- Production zones (gateway, app, AI, data, monitoring, mTLS) extend this design; this ADR covers the compose-level slice.
