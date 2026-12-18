#!/usr/bin/env bash
# WBB Scout installer for macOS. Paste this one line into Terminal:
#
#   curl -fsSL https://raw.githubusercontent.com/maxwinnick/UMich_WBB_Scout/main/install.sh | bash
#
# It downloads the latest release into "~/WBB Scout", then starts the app and opens it in your browser.
# Run it again any time to reinstall or repair: your data and sign-ins live elsewhere and are kept.
set -euo pipefail

REPO="${WBB_REPO:-maxwinnick/UMich_WBB_Scout}"
DEST="${WBB_APP_DIR:-$HOME/WBB Scout}"
say() { printf '\n%s\n' "$*"; }
fail() { printf '\nWBB Scout could not be installed: %s\n' "$*" >&2; exit 1; }

[ "$(uname)" = "Darwin" ] || say "Note: WBB Scout is supported on macOS. Other systems may work but are not tested."
command -v curl >/dev/null || fail "curl is missing."
command -v unzip >/dev/null || fail "unzip is missing."

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

say "Finding the latest version..."
API="https://api.github.com/repos/$REPO/releases/latest"
META="$(curl -fsSL -H 'Accept: application/vnd.github+json' "$API")" || fail "no release found at github.com/$REPO (check your internet connection)."
URL="$(printf '%s' "$META" | grep -o '"browser_download_url": *"[^"]*\.zip"' | head -1 | sed -E 's/.*"(https[^"]*)"/\1/')"
[ -n "$URL" ] || fail "the latest release has no download."
case "$URL" in https://github.com/"$REPO"/*) ;; *) fail "unexpected download address: $URL" ;; esac

say "Downloading $(basename "$URL")..."
curl -fL --progress-bar "$URL" -o "$TMP/app.zip" || fail "the download did not finish. Try again."
if SUM="$(curl -fsSL "$URL.sha256" 2>/dev/null)"; then   # published beside every release
  [ "$(shasum -a 256 "$TMP/app.zip" | awk '{print $1}')" = "$(printf '%s' "$SUM" | awk '{print $1}')" ] \
    || fail "the download does not match its checksum. Try again."
fi

unzip -q "$TMP/app.zip" -d "$TMP/unpacked"
SRC="$(find "$TMP/unpacked" -mindepth 1 -maxdepth 1 -type d | head -1)"
[ -f "$SRC/scripts/start.sh" ] && [ -f "$SRC/frontend/dist/index.html" ] || fail "the download is not a complete WBB Scout release."

if [ -x "$DEST/scripts/start.sh" ]; then   # an older copy: stop it and keep it beside the new one until this works
  "$DEST/scripts/start.sh" stop >/dev/null 2>&1 || true
  rm -rf "$DEST.previous"
  mv "$DEST" "$DEST.previous"
fi
mkdir -p "$(dirname "$DEST")"
mv "$SRC" "$DEST"
chmod +x "$DEST"/*.command "$DEST"/scripts/*.sh

# A real app icon to click: ~/Applications/WBB Scout.app starts the app and opens it in the browser.
APP="$HOME/Applications/WBB Scout.app"
if [ "$(uname)" = "Darwin" ]; then
  mkdir -p "$APP/Contents/MacOS"
  cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>WBB Scout</string>
  <key>CFBundleDisplayName</key><string>WBB Scout</string>
  <key>CFBundleIdentifier</key><string>app.wbbscout.launcher</string>
  <key>CFBundleExecutable</key><string>wbb-scout</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleShortVersionString</key><string>$(cat "$DEST/VERSION" 2>/dev/null || echo 0)</string>
  <key>LSUIElement</key><true/>
</dict></plist>
PLIST
  cat > "$APP/Contents/MacOS/wbb-scout" <<LAUNCH
#!/bin/bash
# Starts WBB Scout (or opens it if it is already running). The first start sets things up for a minute or two.
osascript -e 'display notification "Starting… your browser will open in a moment." with title "WBB Scout"' >/dev/null 2>&1 || true
exec "$DEST/scripts/start.sh" start >> "\$HOME/Library/Application Support/WBB Scout/logs/launcher.log" 2>&1
LAUNCH
  chmod +x "$APP/Contents/MacOS/wbb-scout"
  mkdir -p "$HOME/Library/Application Support/WBB Scout/logs"
fi

say "Installed version $(cat "$DEST/VERSION" 2>/dev/null || echo '?') in: $DEST"
echo "From now on, open \"WBB Scout\" from your Applications folder (in your home folder), Spotlight or Launchpad."
exec "$DEST/scripts/start.sh" start
