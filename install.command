#!/bin/bash
# Mac Map installer. Double-click it in Finder, or run ./install.command in Terminal.
# It builds a small native app from the source in this folder, entirely on your Mac.
# No downloads, no accounts, nothing sent anywhere.
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
APP="${MACMAP_APP:-$HOME/Applications/Mac Map.app}"
BIN="$APP/Contents/MacOS/MacMap"
LOG="$HOME/Library/Logs/macmap-build.log"
mkdir -p "$HOME/Library/Logs"

say() { printf "  %s\n" "$1"; }
fail() { say "$1"; osascript -e "display dialog \"$1\" buttons {\"OK\"} with title \"Mac Map\" with icon caution" >/dev/null 2>&1; exit 1; }

echo "Mac Map installer"

# 1. Folder access. Repos cloned into Desktop or Documents need Terminal to have Full Disk Access.
if ! cat "$DIR/engine/server.py" >/dev/null 2>&1; then
  osascript -e 'display dialog "Terminal needs Full Disk Access to read this folder.\n\n1. Open System Settings\n2. Privacy & Security\n3. Full Disk Access\n4. Turn on Terminal\n\nThen quit Terminal (⌘Q) and run the installer again." buttons {"Open Full Disk Access"} default button 1 with title "Mac Map" with icon caution' >/dev/null 2>&1
  open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"; exit 1
fi

# 2. Tools. Swift and Python 3 come with Apple's free Command Line Tools.
if ! /usr/bin/xcrun --find swiftc >/dev/null 2>&1; then
  say "Apple's Command Line Tools are needed (Swift and Python). Opening the installer…"
  xcode-select --install >/dev/null 2>&1
  fail "Install the Command Line Tools from the window that just opened, then run this installer again."
fi
/usr/bin/python3 -c "import sys; assert sys.version_info >= (3, 8)" 2>/dev/null || fail "Python 3.8 or newer is needed. It comes with the Command Line Tools."

# 3. Your private settings. config/places.json is ignored by Git, so it never ends up in the repo.
if [ ! -f "$DIR/config/places.json" ]; then
  cp "$DIR/config/places.example.json" "$DIR/config/places.json"
  say "Created config/places.json from the example. Edit it to list your own folders."
fi
/usr/bin/python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$DIR/config/places.json" 2>/dev/null || fail "config/places.json isn't valid JSON. Fix it and run the installer again."

# 4. Build the app when it's missing or the Swift source changed.
need_build=0
[ -x "$BIN" ] || need_build=1
for f in "$DIR/app/main.swift" "$DIR/app/Info.plist"; do [ "$f" -nt "$BIN" ] && need_build=1; done
if [ $need_build = 1 ]; then
  say "Building the app (takes about a minute the first time)…"
  mkdir -p "$(dirname "$APP")" "$APP/Contents/MacOS" "$APP/Contents/Resources"
  if ! /usr/bin/xcrun swiftc -O "$DIR/app/main.swift" -o "$BIN" -framework Cocoa -framework WebKit -framework LocalAuthentication > "$LOG" 2>&1; then
    tail -20 "$LOG"; fail "The build failed. Details are in ~/Library/Logs/macmap-build.log"
  fi
  cp "$DIR/app/Info.plist" "$APP/Contents/Info.plist"
  iconutil -c icns "$DIR/app/MacMap.iconset" -o "$APP/Contents/Resources/MacMap.icns" >> "$LOG" 2>&1
fi

# 5. Put the engine, page and settings inside the app, and remember where this folder is,
#    so edits you make here show up when you choose Mac Map → Restart.
cp "$DIR/engine/server.py" "$DIR/web/index.html" "$DIR/config/places.example.json" "$APP/Contents/Resources/"
cp "$DIR/config/places.json" "$APP/Contents/Resources/places.json"
printf "%s" "$DIR" > "$APP/Contents/Resources/source-path.txt"
codesign --force --deep -s - "$APP" >> "$LOG" 2>&1   # ad-hoc signature, made on your Mac
touch "$APP"

# 6. Restart any running copy and open it.
osascript -e 'tell application "Mac Map" to quit' >/dev/null 2>&1; sleep 1
pkill -f "MacMap/runtime/server.py" 2>/dev/null
open "$APP"
say "Done. Mac Map is in ~/Applications and open in its own window."
say "First launch: if it asks, give Mac Map Full Disk Access (it shows you the four steps)."
