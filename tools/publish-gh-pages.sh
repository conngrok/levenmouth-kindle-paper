#!/usr/bin/env bash
# Rebuild the Levenmouth Kindle paper and publish site/ to the gh-pages branch.
# Usage: tools/publish-gh-pages.sh [full|refresh]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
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
