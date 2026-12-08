#!/usr/bin/env bash
# Local quality gate for NexMate (P3-1). Runs entirely on this host: there is
# no CI workflow (GitHub Actions is retired). Run from anywhere:
#
#   scripts/local-checks.sh
#
# Optional overrides:
#   PYTHON=/path/to/python   interpreter with ruff + coverage installed
#
# The legacy vanilla IIFE harness was retired on 2026-12-05 and is not run.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Tool output stays outside the checkout (`ruff.toml`/`.coveragerc` also point
# here). `.gitignore` is shared with the RAG branch and is not modified.
export RUFF_CACHE_DIR="/tmp/nexmate-ruff-cache"
export COVERAGE_FILE="/tmp/nexmate-coverage"

PYTHON_BIN="${PYTHON:-}"
if [[ -z "$PYTHON_BIN" ]]; then
  if [[ -x "$ROOT/.venv/bin/python" ]]; then
    PYTHON_BIN="$ROOT/.venv/bin/python"
  elif [[ -x "/home/nexmate/NexMate/.venv/bin/python" ]]; then
    # Shared host venv (dev tools installed there by P3-1).
    PYTHON_BIN="/home/nexmate/NexMate/.venv/bin/python"
  else
    PYTHON_BIN="python3"
  fi
fi

step() { printf '\n=== %s ===\n' "$1"; }

step "Python: $PYTHON_BIN"
"$PYTHON_BIN" --version

step "ruff check"
"$PYTHON_BIN" -m ruff check .

step "Python coverage (unittest discover)"
PYTHON_DOTENV_DISABLED=1 "$PYTHON_BIN" -m coverage run -m unittest discover -s tests
"$PYTHON_BIN" -m coverage report

step "Frontend typecheck / test / build"
(
  cd frappe_app
  corepack yarn typecheck
  corepack yarn test
  corepack yarn build
)

step "OpenSpec strict validation"
if command -v openspec >/dev/null 2>&1; then
  openspec validate --changes --strict
  openspec validate --specs --strict
elif command -v npx >/dev/null 2>&1; then
  # Pinned per NEXMATE_EXPERTISE/RESEARCH/TAKEOVER_AUDIT.md.
  npx --yes @fission-ai/openspec@1.13.0 validate --changes --strict
  npx --yes @fission-ai/openspec@1.13.0 validate --specs --strict
else
  echo "SKIP: no openspec CLI and no npx; strict OpenSpec validation not run."
fi

for artifact in .coverage .ruff_cache htmlcov; do
  if [[ -e "$ROOT/$artifact" ]]; then
    echo "ERROR: local-check artifact inside checkout: $artifact" >&2
    exit 1
  fi
done

printf '\nAll local checks passed.\n'
