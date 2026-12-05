#!/usr/bin/env bash
# Deploy the current NexMate app to the permanent disposable live site.
#
# Local-only: private Docker Engine in the NexMate WSL distro, published on
# 127.0.0.1:8099. Production sites are never touched. Secrets live in the
# untracked $NEXMATE_LIVE_DIR/.env file and are never printed by this script.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LIVE_DIR="${NEXMATE_LIVE_DIR:-/home/nexmate/nexmate-live}"
COMPOSE_FILE="${NEXMATE_COMPOSE_FILE:-$REPO_ROOT/scripts/live/compose.yaml}"
ENV_FILE="$LIVE_DIR/.env"
SITE="nexmate-live.localhost"
URL="http://localhost:8099"
APP_DIR="$REPO_ROOT/frappe_app"
# The compose mount follows the checkout this script runs from, so the
# auto-deploy checkout never serves another checkout's working tree.
export NEXMATE_APP_DIR="$APP_DIR"
BENCH_DIR="/home/frappe/frappe-bench"
ASSETS_DIR="$BENCH_DIR/sites/assets/erpnext_ai_copilot"

fail() {
  echo "deploy-live: $*" >&2
  exit 1
}

[[ -f "$COMPOSE_FILE" ]] || fail "missing compose file $COMPOSE_FILE"
[[ -f "$ENV_FILE" ]] || fail "missing env file $ENV_FILE (create it with random test-only passwords and chmod 600)"
for key in DB_ROOT_PASSWORD SITE_ADMIN_PASSWORD; do
  grep -Eq "^${key}=.+" "$ENV_FILE" || fail "missing non-empty $key in $ENV_FILE"
done
[[ -d "$APP_DIR" ]] || fail "missing app directory $APP_DIR"

compose() {
  docker compose --project-directory "$LIVE_DIR" --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

# Bring the stack up; restart: unless-stopped keeps it running.
compose up -d

# Build the Vue bundle on the host (the Frappe image has no Node runtime).
BUILD_LOG="$(mktemp "${TMPDIR:-/tmp}/nexmate-live-build.XXXXXX.log")"
trap 'rm -f "$BUILD_LOG"' EXIT
if [[ -d "$APP_DIR/node_modules" ]]; then
  (cd "$APP_DIR" && corepack yarn build) >"$BUILD_LOG" 2>&1 \
    || { tail -40 "$BUILD_LOG" >&2; fail "frontend build failed"; }
else
  echo "deploy-live: warning: $APP_DIR/node_modules is absent; reusing dist from a previous build (a fresh checkout must install Node dependencies first)" >&2
fi

[[ -d "$APP_DIR/erpnext_ai_copilot/public/dist" ]] || fail "missing built dist assets"

# Replace the copied assets and remove stale bare/legacy copies, so a
# retired bundle cannot keep being served and the assets.json lookup cannot
# become ambiguous.
compose exec -T backend rm -rf "$ASSETS_DIR/dist" "$ASSETS_DIR/preview" \
  "$ASSETS_DIR/legacy" "$ASSETS_DIR/copilot.bundle.js" \
  "$ASSETS_DIR/copilot.bundle.css" "$ASSETS_DIR/preview.html"
compose exec -T backend mkdir -p "$ASSETS_DIR/dist" "$ASSETS_DIR/preview"
compose cp "$APP_DIR/erpnext_ai_copilot/public/dist/." "backend:$ASSETS_DIR/dist"
if [[ -d "$APP_DIR/erpnext_ai_copilot/public/preview" ]]; then
  compose cp "$APP_DIR/erpnext_ai_copilot/public/preview/." "backend:$ASSETS_DIR/preview"
fi

# Point the two NexMate bundle keys at the copied build without touching the
# Frappe/ERPNext asset keys.
compose exec -T -w "$BENCH_DIR" backend python3 - <<'PY'
import glob
import json
import os

path = 'sites/assets/assets.json'
with open(path) as handle:
    data = json.load(handle)

js = sorted(glob.glob('sites/assets/erpnext_ai_copilot/dist/copilot.bundle.*.js'))
css = sorted(glob.glob('sites/assets/erpnext_ai_copilot/dist/copilot.bundle.*.css'))
if len(js) != 1 or len(css) != 1:
    raise SystemExit(f'expected one bundle pair, got {js!r} {css!r}')

data['copilot.bundle.js'] = '/assets/erpnext_ai_copilot/dist/' + os.path.basename(js[0])
data['copilot.bundle.css'] = '/assets/erpnext_ai_copilot/dist/' + os.path.basename(css[0])
with open(path, 'w') as handle:
    json.dump(data, handle, indent=4)
PY

# Migrate the live site and clear its cache.
compose exec -T -w "$BENCH_DIR" backend bench --site "$SITE" migrate
compose exec -T -w "$BENCH_DIR" backend bench --site "$SITE" clear-cache

# Refresh processes that cache routes and assets.
compose restart frontend backend websocket >/dev/null

# The owner-facing URL must answer 200.
for _ in $(seq 1 40); do
  code="$(curl -s -o /dev/null -w '%{http_code}' "$URL/" || true)"
  [[ "$code" == "200" ]] && break
  sleep 2
done
[[ "${code:-}" == "200" ]] || {
  compose ps >&2
  fail "no HTTP 200 at $URL (last status: ${code:-none})"
}

# Both built bundles must be served from the live site, not just the page.
asset_paths="$(compose exec -T -w "$BENCH_DIR" backend python3 - <<'PY'
import json

with open('sites/assets/assets.json') as handle:
    data = json.load(handle)
print(data['copilot.bundle.js'])
print(data['copilot.bundle.css'])
PY
)"

while IFS= read -r asset; do
  [[ -n "$asset" ]] || continue
  asset_code="$(curl -s -o /dev/null -w '%{http_code}' "$URL$asset" || true)"
  [[ "$asset_code" == "200" ]] || fail "asset $asset returned $asset_code"
done <<<"$asset_paths"

echo "Live: $URL (HTTP 200, bundle assets verified)"
echo "Site: $SITE"
