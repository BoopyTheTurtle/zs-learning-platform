#!/usr/bin/env bash
# One-time online step: pull the local models named in .env into the `ollama` volume.
# After this, closed mode runs them with no network. Usage: bash scripts/pull-models.sh
set -euo pipefail
export MSYS_NO_PATHCONV=1
cd "$(dirname "$0")/.."

[ -f .env ] || { echo ".env missing: cp .env.example .env" >&2; exit 1; }
get() { grep -E "^$1=" .env | tail -1 | cut -d= -f2-; }
chat_model=$(get GATEWAY_CHAT_MODEL)
embed_model=$(get GATEWAY_EMBEDDING_MODEL)
[ -n "$chat_model" ] && [ -n "$embed_model" ] || { echo "set GATEWAY_CHAT_MODEL and GATEWAY_EMBEDDING_MODEL in .env" >&2; exit 1; }

compose=(docker compose -f docker-compose.yml -f docker-compose.online.yml --profile local-llm)
"${compose[@]}" up -d ollama
for model in "$embed_model" "$chat_model"; do
  echo "== pulling $model"
  "${compose[@]}" exec -T ollama ollama pull "$model"
done
"${compose[@]}" exec -T ollama ollama list
"${compose[@]}" stop ollama
echo "models are in the ollama volume; closed mode can use them offline."
