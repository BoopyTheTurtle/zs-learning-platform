#!/usr/bin/env bash
# Lint and test everything. Same checks CI runs. Usage: bash scripts/check.sh
set -euo pipefail
cd "$(dirname "$0")/.."

python -I scripts/repo_checks.py
uv run --with pyyaml --with pydantic python -I scripts/validate_content.py

for service in core knowledge ai-gateway; do
  echo "== $service"
  (cd "services/$service" && uv sync -q && uv run ruff check . && uv run ruff format --check . && uv run pytest -q)
done

echo "== eval"
(cd eval && uv sync -q && uv run ruff check . && uv run ruff format --check . && uv run pytest -q)

echo "== web"
(cd web && npm ci --silent && npm run lint && npm test && npm run build)
