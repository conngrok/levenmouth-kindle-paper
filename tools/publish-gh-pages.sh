#!/usr/bin/env bash
# Rebuild the Levenmouth Kindle paper from a *clean* checkout of committed
# origin/main, then publish that build's site/ to the gh-pages branch.
# Never builds from the dirty working tree, so uncommitted preview work
# cannot go live. The watcher and twice-daily loop invoke this script on
# each publish, so they pick up this file without a restart.
# Usage: tools/publish-gh-pages.sh [full|refresh]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
LOCK="${PUBLISH_LOCK:-$ROOT/logs/publish.lock}"
WORKDIR="${PUBLISH_WORKTREE:-$ROOT/.publish-tree}"
mkdir -p "$ROOT/logs"
exec 9>"$LOCK"
if [[ "${KINDLE_WATCH_SKIP_IF_LOCKED:-}" == "1" ]]; then
  if ! flock -n 9; then
    echo "publish already running; skipping"
    exit 0
  fi
else
  if ! flock -w 900 9; then
    echo "could not get publish lock" >&2
    exit 1
  fi
fi
MODE="${1:-refresh}"

# Refresh origin/main and check out that committed tip in a separate worktree.
# Do not write credentials into .git/config; one-shot helper only if GH_TOKEN is set.
fetch_main() {
  if [[ -n "${GH_TOKEN:-}" ]]; then
    git -c credential.helper= -c credential.helper='!f() { echo "username=x-access-token"; echo "password=${GH_TOKEN}"; }; f' \
      fetch --quiet origin main
  else
    git fetch --quiet origin main
  fi
}
fetch_main
REF="$(git rev-parse origin/main)"
if [[ -z "$REF" ]]; then
  echo "could not resolve origin/main" >&2
  exit 1
fi

if [[ -e "$WORKDIR/.git" || -f "$WORKDIR/.git" ]]; then
  git -C "$WORKDIR" checkout --detach --quiet "$REF"
  git -C "$WORKDIR" reset --hard --quiet "$REF"
  git -C "$WORKDIR" clean -fd --quiet
else
  rm -rf "$WORKDIR"
  git worktree add --detach --quiet "$WORKDIR" "$REF"
fi
HEAD="$(git -C "$WORKDIR" rev-parse HEAD)"
if [[ "$HEAD" != "$REF" ]]; then
  echo "publish worktree HEAD $HEAD does not match origin/main $REF" >&2
  exit 1
fi
if [[ -n "$(git -C "$WORKDIR" status --porcelain)" ]]; then
  echo "publish worktree is dirty; refusing to build" >&2
  exit 1
fi
echo "building from origin/main $REF in $WORKDIR"

# Use the checkout's already-installed venv at ROOT (not copied into the worktree).
(
  cd "$WORKDIR"
  "$ROOT/.venv/bin/python" build.py --mode "$MODE" --out site
)
test -d "$WORKDIR/site"
test -f "$WORKDIR/site/api/display"

work="$(mktemp -d)"
cp -a "$WORKDIR/site/." "$work/"
cd "$work"
git init -q
git checkout -q -b gh-pages
git config user.name "Boards"
git config user.email "boards@local"
git add -A
git commit -q -m "Publish Levenmouth paper $(date -u +%Y-%m-%dT%H:%M:%SZ) from $REF"
git remote add origin "https://github.com/conngrok/levenmouth-kindle-paper.git"
if [[ -n "${GH_TOKEN:-}" ]]; then
  git -c credential.helper= -c credential.helper='!f() { echo "username=x-access-token"; echo "password=${GH_TOKEN}"; }; f' \
    push -q -f origin gh-pages
else
  git push -q -f origin gh-pages
fi
echo "published $(python3 -c 'import json;print(json.load(open("api/display"))["image_url"])' 2>/dev/null || cat api/display) from $REF"
