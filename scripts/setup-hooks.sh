#!/usr/bin/env bash
# Install the local git hooks: secret scan, no commits on main, no pushes to main.
# Run once per clone: bash scripts/setup-hooks.sh (worktrees share the clone's hooks).
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v pre-commit >/dev/null 2>&1; then
  if command -v uv >/dev/null 2>&1; then
    uv tool install pre-commit
  else
    echo "pre-commit is missing. Install it with: pip install pre-commit (or: uv tool install pre-commit)" >&2
    exit 1
  fi
fi

# Commit-time checks (secret scan, no commits on main) run through the pre-commit framework.
pre-commit install --hook-type pre-commit

# The push guard is a native hook so it sees every ref being pushed.
hooks_dir="$(git rev-parse --git-path hooks)"
if [ -f "$hooks_dir/pre-push" ] && ! cmp -s scripts/hooks/pre-push "$hooks_dir/pre-push"; then
  mv "$hooks_dir/pre-push" "$hooks_dir/pre-push.bak"
  echo "existing pre-push hook saved as pre-push.bak"
fi
cp scripts/hooks/pre-push "$hooks_dir/pre-push"
chmod +x "$hooks_dir/pre-push"

echo "hooks installed: secret scan, no commits on main, no pushes to main."
