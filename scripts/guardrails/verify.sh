#!/usr/bin/env bash
set -euo pipefail

LEVEL="L1"
BASE=""
FRONTEND_DIR=""
SKIP_DIFF=0
CONFIRM_YES=0

while [ $# -gt 0 ]; do
  case "$1" in
    --level) LEVEL="${2:-L1}"; shift 2 ;;
    --base) BASE="${2:-}"; shift 2 ;;
    --frontend-dir) FRONTEND_DIR="${2:-}"; shift 2 ;;
    --skip-diff) SKIP_DIFF=1; shift ;;
    --yes|-y) CONFIRM_YES=1; shift ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

case "$LEVEL" in
  L0|L1|L2|L3) ;;
  *) echo "Invalid --level: $LEVEL (expected L0|L1|L2|L3)" >&2; exit 2 ;;
esac

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

# Auto-activate repo-local virtualenv if none is active
if [ -z "${VIRTUAL_ENV:-}" ]; then
  for venv_bin in "$REPO_ROOT/.venv/Scripts" "$REPO_ROOT/.venv/bin" "$REPO_ROOT/venv/Scripts" "$REPO_ROOT/venv/bin"; do
    if [ -d "$venv_bin" ]; then
      export PATH="${venv_bin}:${PATH}"
      break
    fi
  done
fi

PYTHON_BIN="${PYTHON_BIN:-python}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  PYTHON_BIN="python3"
fi

if [ -z "$FRONTEND_DIR" ]; then
  for candidate in frontend frontend_app web; do
    if [ -f "$candidate/package.json" ]; then
      FRONTEND_DIR="$candidate"
      break
    fi
  done
fi

FAILED=0
run_step() {
  local name="$1"; shift
  local allow5="${ALLOW_EXIT_5:-0}"
  echo ""
  echo "=== [${name}] ==="
  set +e
  "$@"
  local rc=$?
  set -e
  if [ "$rc" -eq 0 ] || { [ "$allow5" -eq 1 ] && [ "$rc" -eq 5 ]; }; then
    echo "--> ${name}: PASS"
  else
    echo "--> ${name}: FAIL (exit=${rc})"
    FAILED=1
  fi
}

# L0 checks
if [ -n "$FRONTEND_DIR" ]; then
  run_step "frontend-lint" npm --prefix "$FRONTEND_DIR" run lint
  if [ -f "$FRONTEND_DIR/tests/no_undef_guard.test.mjs" ]; then
    run_step "frontend-no-undef" node --test "$FRONTEND_DIR/tests/no_undef_guard.test.mjs"
  fi
  run_step "frontend-build" npm --prefix "$FRONTEND_DIR" run build
else
  echo ""
  echo "=== [frontend-checks] SKIPPED: No frontend directory found ==="
fi

# L1 checks
if [ "$LEVEL" = "L1" ] || [ "$LEVEL" = "L2" ] || [ "$LEVEL" = "L3" ]; then
  if command -v ruff >/dev/null 2>&1; then
    run_step "backend-ruff" ruff check .
  else
    echo ""
    echo "=== [backend-ruff] ==="
    echo "ERROR: 'ruff' not found. Run: pip install -r requirements-dev.txt" >&2
    echo "--> backend-ruff: FAIL (ruff missing)"
    FAILED=1
  fi
  ALLOW_EXIT_5=1 run_step "backend-unit-tests" "$PYTHON_BIN" -m pytest -m "not integration" -q
  if [ "$SKIP_DIFF" -eq 1 ]; then
    echo ""
    echo "=== [diff-guardrails] SKIPPED: --skip-diff ==="
  elif [ -n "$BASE" ]; then
    run_step "diff-guardrails" "$PYTHON_BIN" scripts/guardrails/check_diff.py --base "$BASE"
  else
    run_step "diff-guardrails" "$PYTHON_BIN" scripts/guardrails/check_diff.py
  fi
fi

# L2 checks
if [ "$LEVEL" = "L2" ] || [ "$LEVEL" = "L3" ]; then
  ALLOW_EXIT_5=1 run_step "backend-redline-tests" "$PYTHON_BIN" -m pytest -m "redline and not integration" -q
  if [ -z "${TEST_DATABASE_URL:-}" ]; then
    echo ""
    echo "=== [backend-integration] SKIPPED: TEST_DATABASE_URL not set ==="
  else
    ALLOW_EXIT_5=1 run_step "backend-integration" "$PYTHON_BIN" -m pytest -m integration -v
  fi
fi

# L3 checks
if [ "$LEVEL" = "L3" ]; then
  echo ""
  echo "=== [l3-manual-checklist] ==="
  echo "  1. Database backup completed and verified"
  echo "  2. Feature flag / staged rollout ready (default OFF)"
  echo "  3. Staging / demo environment verified"
  echo "  4. Written rollback plan & down/compensation script ready"
  if [ "$CONFIRM_YES" -eq 1 ] || [ "${L3_CONFIRM:-}" = "yes" ]; then
    echo "--> l3-manual-checklist: PASS (confirmed via flag/env)"
  elif [ -t 0 ]; then
    ans=""
    read -r -p "Confirm L3 checklist ready? [y/N]: " ans || ans=""
    if [[ "${ans:-}" =~ ^[yY]$ ]]; then
      echo "--> l3-manual-checklist: PASS"
    else
      echo "--> l3-manual-checklist: FAIL"
      FAILED=1
    fi
  else
    echo "Non-interactive stdin detected: re-run with --yes or L3_CONFIRM=yes after completing L3 checklist."
    echo "--> l3-manual-checklist: FAIL (not confirmed)"
    FAILED=1
  fi
fi

echo ""
if [ "$FAILED" -ne 0 ]; then
  echo "=== Guardrails Summary (Level: ${LEVEL}): FAIL ==="
  exit 1
fi
echo "=== Guardrails Summary (Level: ${LEVEL}): PASS ==="
