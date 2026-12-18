#!/usr/bin/env bash
# Build the zip coaches and staff download: wbb-scout-<version>.zip, written to wbb-scout/release/.
# Contents = files TRACKED IN GIT (so no database, raw cache, .env, survey export or log can slip in) minus developer
# material, plus the built web app. Runs from any directory; needs Node 20+.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="${1:-$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$ROOT/.claude-plugin/plugin.json")}"
OUT="$ROOT/release"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
NAME="wbb-scout-$VERSION"

(cd "$ROOT/frontend" && npm ci --no-audit --no-fund --loglevel=error && npm run build)

cd "$ROOT"
if [ -n "$(git status --porcelain -- . ':!release')" ]; then
  echo "warning: uncommitted changes under wbb-scout/ are NOT in the release (it is built from the last commit)." >&2
fi
mkdir -p "$STAGE/$NAME"
git archive --format=tar HEAD -- backend/app backend/pyproject.toml scripts data/reference data/manual .env.example \
  README.md START-HERE.md "Start WBB Scout.command" "Stop WBB Scout.command" "WBB Scout Settings.command" \
  "Load My Data.command" | tar -x -C "$STAGE/$NAME"
mkdir -p "$STAGE/$NAME/frontend"
cp -R "$ROOT/frontend/dist" "$STAGE/$NAME/frontend/dist"
echo "$VERSION" > "$STAGE/$NAME/VERSION"
# where staff copies look for updates: the GitHub repository this release is built from (owner/name)
REPO="${GITHUB_REPOSITORY:-$(git config --get remote.origin.url 2>/dev/null | sed -E 's#^(git@github\.com:|https://github\.com/)##; s#\.git$##')}"
if [ -n "$REPO" ]; then echo "$REPO" > "$STAGE/$NAME/UPDATE_REPO"; else echo "warning: no GitHub remote, so this release cannot update itself." >&2; fi

# belt and braces: nothing that looks like data or a secret may be in the zip
if find "$STAGE" \( -name '*.duckdb*' -o -name '.env' -o -name '*.log' -o -path '*/data/raw/*' -o -name 'env' \) | grep -q .; then
  echo "refusing to build: data or secrets found in the staged release" >&2; exit 1
fi
mkdir -p "$OUT"
rm -f "$OUT/$NAME.zip"
(cd "$STAGE" && zip -qr "$OUT/$NAME.zip" "$NAME")
# the in-app updater checks the download against this before installing it
(cd "$OUT" && shasum -a 256 "$NAME.zip" | awk '{print $1}' > "$NAME.zip.sha256")
echo "built $OUT/$NAME.zip ($(du -h "$OUT/$NAME.zip" | cut -f1))"
