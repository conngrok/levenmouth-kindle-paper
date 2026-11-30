#!/usr/bin/env bash
# Rebuild the Levenmouth Kindle paper and publish site/ to the gh-pages branch.
# Usage: tools/publish-gh-pages.sh [full|refresh]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
LOCK="${PUBLISH_LOCK:-$ROOT/logs/publish.lock}"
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
.venv/bin/python build.py --mode "$MODE"
test -d site
test -f site/api/display
work="$(mktemp -d)"
cp -a site/. "$work/"
cd "$work"
git init -q
git checkout -q -b gh-pages
git config user.name "Boards"
git config user.email "boards@local"
git add -A
git commit -q -m "Publish Levenmouth paper $(date -u +%Y-%m-%dT%H:%M:%SZ)"
git remote add origin "https://github.com/conngrok/levenmouth-kindle-paper.git"
git push -q -f origin gh-pages
echo "published $(python3 -c 'import json;print(json.load(open("api/display"))["image_url"])' 2>/dev/null || cat api/display)"
