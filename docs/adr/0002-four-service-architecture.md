# ADR-0002: Four services with OpenAPI contracts

Status: accepted, 2026-10-26

## Context

Principle 2 demands separable modules with documented interfaces. Four people, each driving AI agents, must work in parallel without colliding.

## Decision

Four deployable services: `web`, `core`, `knowledge`, `ai-gateway`. They share one Postgres instance (separate schemas per service) and one object store. Each service owns its schema and migrations; no service reads another's tables. Services talk over HTTP according to the OpenAPI files in `contracts/`. A contract change lands in its own PR first. Each service's tests include a conformance check between its running app and its contract file.

## Consequences

- Module boundaries match code ownership, which keeps merge conflicts rare.
- Cross-service calls add latency and failure modes; each client sets timeouts and handles errors.
- A shared database instance eases operations now; schemas split cleanly into separate databases later.
- Services avoid shared code libraries; small duplication beats coupling.
