# ADR-0008: Synthetic and public data only in the prototype

Status: accepted, 2026-10-26

## Context

The repo lives on GitHub and code runs on personal laptops. Customer documents may be service information or restricted.

## Decision

The repo, the dev machines, and any hosted model see only synthetic or public material. No real National Guard document enters git, an issue, a PR, a prompt, or a screenshot. Real material waits for an environment the customer approves. The repo is private, secrets live in `.env` (git-ignored), and CI scans for committed secrets and `.env` files.

## Consequences

- We write a synthetic Latvian corpus (doctrine-style text, quiz material) early; it carries the demo and the eval set.
- Hosted models are allowed for the ceiling comparison and fallback because the data is synthetic.
- The gateway's classification policy still ships, so the production path stays safe.
