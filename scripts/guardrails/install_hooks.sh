#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

git config core.hooksPath .githooks
chmod +x .githooks/pre-push scripts/guardrails/verify.sh scripts/guardrails/install_hooks.sh

for exec_script in .githooks/pre-push scripts/guardrails/install_hooks.sh scripts/guardrails/verify.sh; do
  if [ -f "$exec_script" ] && git ls-files --error-unmatch "$exec_script" >/dev/null 2>&1; then
    git update-index --chmod=+x "$exec_script"
  fi
done

CONFIGURED="$(git config --get core.hooksPath)"
if [ "$CONFIGURED" != ".githooks" ]; then
  echo "[install_hooks] Unexpected core.hooksPath: $CONFIGURED" >&2
  exit 1
fi

echo "[install_hooks] Git core.hooksPath configured to '.githooks'."
echo "[install_hooks] pre-push guardrails active for:"
echo "  - diff guardrails (scripts/guardrails/check_diff.py)"
echo "  - Python changes: ruff check . + pytest -m 'redline and not integration'"
echo "  - frontend changes (if detected): npm run lint"
