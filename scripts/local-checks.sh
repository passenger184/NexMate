#!/usr/bin/env bash
# Local quality gate for NexMate (P3-1). Runs entirely on this host: there is
# no CI workflow (GitHub Actions is retired). Run from anywhere:
#
#   scripts/local-checks.sh
#
# Optional overrides:
#   PYTHON=/path/to/python   interpreter with ruff + coverage installed
#   SKIP_OPENSPEC=1          skip the OpenSpec step (avoids the npx fetch)
#
# The legacy vanilla IIFE harness was retired on 2026-12-05 and is not run.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Tool output stays outside the checkout in a private, per-user cache root
# (no shared/predictable /tmp paths). `.gitignore` is shared with the RAG
# branch and is not modified.
CACHE_ROOT="${XDG_CACHE_HOME:-$HOME/.cache}/nexmate"
mkdir -p "$CACHE_ROOT"
chmod 700 "$CACHE_ROOT"
export RUFF_CACHE_DIR="$CACHE_ROOT/ruff"
export COVERAGE_FILE="$CACHE_ROOT/coverage"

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
if [[ "${SKIP_OPENSPEC:-0}" == "1" ]]; then
  echo "SKIP: SKIP_OPENSPEC=1 (no network fetch)"
elif command -v openspec >/dev/null 2>&1; then
  openspec validate --changes --strict
  openspec validate --specs --strict
elif command -v npx >/dev/null 2>&1; then
  # Manual-only fallback. This fetches and executes the exactly pinned
  # third-party CLI @fission-ai/openspec@1.13.0 (the version recorded in
  # NEXMATE_EXPERTISE/RESEARCH/TAKEOVER_AUDIT.md) from the npm registry as the
  # local user. It is not a project or runtime dependency. Set
  # SKIP_OPENSPEC=1 to run every other check without this network fetch.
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
