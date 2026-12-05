#!/usr/bin/env bash
# Poll GitHub main and redeploy the disposable 8099 site when it moves.
#
# Runs as the `nexmate-live-deploy` systemd service in the NexMate WSL
# distro. The deploy checkout is owned by this watcher: never edit it,
# never push from it. Push to GitHub instead.
set -uo pipefail

REPO="${NEXMATE_DEPLOY_REPO:-/home/nexmate/nexmate-deploy}"
BRANCH="${NEXMATE_DEPLOY_BRANCH:-main}"
LOG="${NEXMATE_DEPLOY_LOG:-/home/nexmate/nexmate-live/auto-deploy.log}"

cd "$REPO" || { echo "auto-deploy: missing $REPO" >&2; exit 1; }
exec >>"$LOG" 2>&1
echo "[$(date -Is)] watcher start ($REPO, origin/$BRANCH)"

while true; do
  if git fetch --quiet origin "$BRANCH"; then
    local_head="$(git rev-parse HEAD)"
    remote_head="$(git rev-parse "origin/$BRANCH")"
    if [[ "$local_head" != "$remote_head" ]]; then
      echo "[$(date -Is)] deploying $remote_head (was $local_head)"
      if git reset --hard "origin/$BRANCH" && ./scripts/deploy-live.sh; then
        echo "[$(date -Is)] deploy ok $remote_head"
      else
        echo "[$(date -Is)] deploy failed $remote_head; retrying in 5 minutes"
        sleep 300
        continue
      fi
    fi
  else
    echo "[$(date -Is)] git fetch failed; retrying in 60 seconds"
  fi
  sleep 60
done
