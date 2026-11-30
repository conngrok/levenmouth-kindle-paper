#!/usr/bin/env bash
# Rebuild the Kindle paper when Connor's Gazette note changes.
# Checks kindle_message.json about every 15 minutes and, only if the sha or
# updatedAt has changed, runs a full publish. Uses the same lock file as
# tools/publish-gh-pages.sh so this cannot overlap the twice-daily run.
# Does not use Grok. Do not start this until Connor approves.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LOG="$ROOT/logs/kindle-message-watch.log"
STATE="$ROOT/logs/kindle-message.state"
INTERVAL=900
OWNER="conngrok"
REPO="fife-notes-data"
PATH_NAME="kindle_message.json"
BRANCH="main"

mkdir -p "$ROOT/logs"
cd "$ROOT"

log() {
  echo "$(TZ=Europe/London date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"
}

# Fetch sha + updatedAt. Never print the token or the Authorization header.
current_meta() {
  "$ROOT/.venv/bin/python" - << 'PY'
import base64, json, os, sys, urllib.error, urllib.request

token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
if not token:
    print("NO_TOKEN", file=sys.stderr)
    sys.exit(2)

url = "https://api.github.com/repos/conngrok/fife-notes-data/contents/kindle_message.json?ref=main"
req = urllib.request.Request(url, headers={
    "Accept": "application/vnd.github+json",
    "Authorization": f"Bearer {token}",
    "X-GitHub-Api-Version": "2022-11-28",
    "Cache-Control": "no-store",
    "User-Agent": "levenmouth-kindle-message-watch",
})
try:
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
except urllib.error.HTTPError as exc:
    if exc.code == 404:
        print("missing\t")
        sys.exit(0)
    print(f"http_{exc.code}", file=sys.stderr)
    sys.exit(1)
except Exception as exc:
    print(type(exc).__name__, file=sys.stderr)
    sys.exit(1)

sha = payload.get("sha") or ""
updated = ""
try:
    raw = base64.b64decode(str(payload.get("content") or ""), validate=False)
    doc = json.loads(raw.decode("utf-8"))
    if isinstance(doc, dict):
        updated = str(doc.get("updatedAt") or "")
except Exception:
    updated = ""
print(f"{sha}\t{updated}")
PY
}

check_once() {
  if [[ -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}" ]]; then
    log "no GH_TOKEN, skipping this check"
    return 0
  fi
  meta="$(current_meta 2>>"$LOG")" || {
    log "could not read kindle_message.json this round"
    return 0
  }
  prev=""
  if [[ -f "$STATE" ]]; then
    prev="$(cat "$STATE")"
  fi
  if [[ "$meta" == "$prev" ]]; then
    log "no change"
    return 0
  fi
  log "kindle message changed, starting full publish"
  KINDLE_WATCH_SKIP_IF_LOCKED=1 "$ROOT/tools/publish-gh-pages.sh" full >> "$LOG" 2>&1
  status=$?
  log "publish exit $status"
  if [[ $status -eq 0 ]]; then
    printf '%s\n' "$meta" > "$STATE"
  fi
}

log "watcher started (interval ${INTERVAL}s); not publishing until a change is seen"
# Remember the current sha so the first loop does not republish on startup.
if meta="$(current_meta 2>>"$LOG")"; then
  printf '%s\n' "$meta" > "$STATE"
  log "initial state recorded"
else
  log "could not record initial state (will retry)"
fi

while true; do
  sleep "$INTERVAL"
  check_once
done
