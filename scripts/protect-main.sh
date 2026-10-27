#!/usr/bin/env bash
# Protect main on GitHub. Needs GitHub Pro (private repo) and `gh auth login`.
# Not usable until the owner's plan supports branch protection on private repos.
# Until then scripts/setup-hooks.sh and the CI main-guard job stand in (docs/WORKFLOW.md).
# Run once after upgrading: bash scripts/protect-main.sh
set -euo pipefail

REPO="${1:-BoopyTheTurtle/zs-learning-platform}"

gh api -X PUT "repos/${REPO}/branches/main/protection" \
  -H "Accept: application/vnd.github+json" --input - <<'JSON'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["core", "knowledge", "ai-gateway", "web", "repo-checks"]
  },
  "enforce_admins": false,
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "require_code_owner_reviews": true,
    "dismiss_stale_reviews": true
  },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON

gh api -X PATCH "repos/${REPO}" -f allow_squash_merge=true -f allow_merge_commit=false \
  -f allow_rebase_merge=false -f delete_branch_on_merge=true >/dev/null
echo "main protected on ${REPO}"
