#!/bin/bash
# Builds the downloadable Mac Map.app (universal: Apple Silicon + Intel) and a DMG.
# The engine is packaged with PyInstaller, so the app needs no Python, Xcode or git on the user's Mac.
# Usage: packaging/build-app.sh <version> <python3 with PyInstaller, universal2>
set -euo pipefail
VERSION="${1:-0.0.0}"; PY="${2:-python3}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; OUT="$ROOT/dist"; APP="$OUT/Mac Map.app"
rm -rf "$OUT" "$ROOT/build"; mkdir -p "$OUT"

echo "== 1. Engine (self-contained, universal2)"
"$PY" -m PyInstaller --onefile --name macmap-engine --target-arch universal2 --noconfirm --clean \
  --distpath "$ROOT/build/engine" --workpath "$ROOT/build/pyi" --specpath "$ROOT/build" "$ROOT/engine/server.py"
lipo -info "$ROOT/build/engine/macmap-engine"

echo "== 2. Swift app (arm64 + x86_64)"
for arch in arm64 x86_64; do
  swiftc -O -target "$arch-apple-macos12.0" "$ROOT/app/main.swift" -o "$ROOT/build/MacMap-$arch" \
    -framework Cocoa -framework WebKit -framework LocalAuthentication
done
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
lipo -create "$ROOT/build/MacMap-arm64" "$ROOT/build/MacMap-x86_64" -output "$APP/Contents/MacOS/MacMap"

echo "== 3. Assemble"
cp "$ROOT/build/engine/macmap-engine" "$APP/Contents/MacOS/macmap-engine"
cp "$ROOT/app/Info.plist" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $VERSION" "$APP/Contents/Info.plist"
iconutil -c icns "$ROOT/app/MacMap.iconset" -o "$APP/Contents/Resources/MacMap.icns"
cp "$ROOT/web/index.html" "$ROOT/config/places.default.json" "$ROOT/config/places.example.json" "$APP/Contents/Resources/"
cp "$ROOT/engine/server.py" "$APP/Contents/Resources/"     # readable source of what runs, for anyone who wants to check

echo "== 4. Sign (ad-hoc, inside-out)"
codesign --force -s - --timestamp=none "$APP/Contents/MacOS/macmap-engine"
codesign --force -s - --timestamp=none "$APP"
codesign --verify --deep --strict --verbose=2 "$APP"

echo "== 5. Smoke test: the packaged engine starts and serves the page with no Python installed"
T="$(mktemp -d)"; mkdir -p "$T/home/Documents"; echo hello > "$T/home/Documents/note.txt"
HOME="$T/home" MACMAP_DATA="$T/data" MACMAP_PORT=8797 MACMAP_WEB_DIR="$APP/Contents/Resources" \
  MACMAP_CONFIG="$APP/Contents/Resources/places.default.json" "$APP/Contents/MacOS/macmap-engine" > "$T/log" 2>&1 &
EP=$!
for i in $(seq 1 60); do curl -fs http://127.0.0.1:8797/version >/dev/null 2>&1 && break; sleep 0.5; done
V=$(curl -fs http://127.0.0.1:8797/version); curl -fs http://127.0.0.1:8797/ -o "$T/page.html"
grep -q "Mac Map" "$T/page.html" || { echo "FAIL: page not served"; cat "$T/log"; exit 1; }
echo "OK: packaged engine $V serves the page"
kill $EP

echo "== 5b. Launch the real app: it must start its built-in engine"
"$APP/Contents/MacOS/MacMap" > "$T/app.log" 2>&1 &
AP=$!
for i in $(seq 1 60); do curl -fs http://127.0.0.1:8765/version >/dev/null 2>&1 && break; sleep 0.5; done
AV=$(curl -fs http://127.0.0.1:8765/version) || { echo "FAIL: the app did not start its engine"; cat "$T/app.log"; tail -20 "$HOME/Library/Logs/macmap.log" 2>/dev/null; exit 1; }
pgrep -fl "Contents/MacOS/macmap-engine" || { echo "FAIL: engine is not the bundled one"; exit 1; }
echo "OK: Mac Map.app started its built-in engine $AV"
kill $AP 2>/dev/null; pkill -f "Contents/MacOS/macmap-engine" 2>/dev/null || true; sleep 1

echo "== 6. DMG"
STAGE="$ROOT/build/dmg"; rm -rf "$STAGE"; mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"; ln -s /Applications "$STAGE/Applications"
cp "$ROOT/packaging/If macOS blocks Mac Map.txt" "$STAGE/"
hdiutil create -volname "Mac Map" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$OUT/Mac-Map.dmg"
shasum -a 256 "$OUT/Mac-Map.dmg" | tee "$OUT/Mac-Map.dmg.sha256"
ls -la "$OUT"
