# ADR-0006: Identity behind a port; local JWT now, OIDC later

Status: accepted, 2026-10-26

## Context

The customer will want single sign-on and multi-factor authentication. The prototype cannot wait for their identity provider.

## Decision

Each service verifies bearer tokens through its own `identity` module. The prototype's `core` issues HS256 JWTs after a local login; the shared dev secret comes from the environment. Claims: `sub`, `roles`, `clearance`, `locale`. Authorization combines role checks with the clearance attribute. An OIDC provider later replaces the verifier (JWKS validation) and the issuer, and nothing else changes.

## Consequences

- The shared HS256 secret suits development only; production uses asymmetric keys from the identity provider.
- Roles and clearance come from tokens, so revocation depends on short token lifetimes.
- Service-to-service calls use their own service principals (`service:ai`, `service:core`).
