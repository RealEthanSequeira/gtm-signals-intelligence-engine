#!/usr/bin/env bash
# Commit Codex's changes, push a branch, open a PR, and post the cost report.
# Order matters: the paid work product (branch + PR) lands BEFORE any reporting,
# and reporting failures never fail the run.
set -euo pipefail
final_msg=$(cat /tmp/codex-final-message.md 2>/dev/null || echo "(Codex produced no final message)")
USAGE_MD="$(bash .github/codex/usage.sh 2>/dev/null || true)"
[ -z "$USAGE_MD" ] && USAGE_MD="Token usage unavailable; see the run log: $RUN_URL"
if git diff --quiet HEAD && [ -z "$(git ls-files --others --exclude-standard)" ]; then
  gh issue comment "$NUM" --body "Codex ran but made no code changes.
$USAGE_MD
Run log: $RUN_URL" || true
  exit 0
fi
branch="codex/issue-${NUM}-run-${GITHUB_RUN_ID}"
git config user.name "codex-build[bot]"
git config user.email "codex-build[bot]@users.noreply.github.com"
git checkout -b "$branch"
git add -A
# GITHUB_TOKEN cannot push workflow-file changes; drop any from the commit.
# CI workflow is added separately by the repo owner.
git reset -q -- .github/workflows 2>/dev/null || true
git checkout -- .github/workflows 2>/dev/null || true
git clean -fdq -- .github/workflows 2>/dev/null || true
git commit -m "codex: issue #${NUM} - ${TITLE}"
git push -u origin "$branch"
pr_url=$(gh pr create --base main --head "$branch" --title "codex: #${NUM} ${TITLE}" --body "$final_msg

Run log: $RUN_URL")
gh pr comment "$pr_url" --body "### Token usage and estimated cost
$USAGE_MD
Run log: $RUN_URL" || true
gh issue comment "$NUM" --body "Codex build finished: $pr_url
$USAGE_MD" || true
