# Threat model (initial, v0)

Status: draft, 2026-10-26. Covers requirement SEC-12. Grows each day.

## Trust boundaries

```mermaid
flowchart LR
  subgraph untrusted[Untrusted]
    browser([Browser])
    docs[/Uploaded documents/]
    ext[[External model providers]]
  end
  subgraph platform[Platform network]
    web
    core
    knowledge
    gw[ai-gateway]
    db[(Postgres)]
    obj[(Object store)]
  end
  browser -->|TLS, JWT| web
  browser -->|TLS, JWT| core
  browser -->|TLS, JWT| knowledge
  docs -->|upload, scan| knowledge
  core --> knowledge
  core --> gw
  knowledge --> gw
  core --> db
  knowledge --> db
  knowledge --> obj
  gw -->|policy-gated egress| ext
```

Only `ai-gateway` may open connections to external hosts. Documents cross the first boundary on upload; model output crosses the second on its way back.

The gateway answers only the services named in `GATEWAY_ALLOWED_CALLERS`, by default core and knowledge, and only for its configured chat and embedding models (SEC-08). A person's token gets 403. The gateway logs each refused caller with its subject and never the token.

## Threats and mitigations

| # | Threat | Mitigation | Status |
|---|---|---|---|
| T1 | Malicious document carries malware | Scan at intake behind the `Scanner` interface; type and size limits | Stub |
| T2 | Document contains prompt injection | Treat retrieved text as data; strip patterns; validate citations; poisoned-doc eval | Planned |
| T3 | Learner reads documents above their clearance | Classification filter in the retrieval SQL; tests per clearance level | Planned |
| T4 | AI publishes or alters content | `knowledge_ai_ro` role; proposals workflow; `service:ai` permissions | Planned |
| T5 | Revoked document still served | Chunks and embeddings deleted in the revoke transaction; revoke test | Planned |
| T6 | Sensitive data leaves via a hosted model | Gateway egress policy by classification; synthetic-only prototype data | Planned |
| T7 | Stolen token or weak login | Short token lifetimes; OIDC with MFA later (SEC-02) | Later |
| T8 | Secrets committed to git | `.env` ignored; CI secret scan | Planned |
| T9 | Compromised dependency | Lockfiles; dependency audit in CI | Planned |
| T10 | No trace of who approved what | Audit events for approve, publish, revoke, role change | Planned |
| T11 | Model output leaks other users' data | Retrieval filtered per user before prompting; no cross-user context | Planned |
| T12 | Runaway AI cost or denial of service | Token counters and per-user limits in the gateway | Planned |

## Open points

Classification categories, permitted environments, and retention periods await customer decisions O1 and O3 (see the spec, section 12).
