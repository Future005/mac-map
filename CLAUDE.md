# CLAUDE.md — working on Mac Map

You are helping someone build, install or change Mac Map on **their own Mac**. Read this first.

## What this is
An offline macOS app. A Swift shell (`app/main.swift`) shows a local web interface (`web/index.html`) served by a Python standard-library engine (`engine/server.py`) on `127.0.0.1:8765`.

## Hard rules (do not break these)
1. **No network.** Never add code that makes outbound requests, loads remote fonts or scripts, adds analytics, or calls an AI or cloud API. The engine must stay bound to 127.0.0.1.
2. **No new dependencies.** Python standard library only; Swift with system frameworks only (Cocoa, WebKit, LocalAuthentication, CoreServices). No npm, no pip, no build step for the web page.
3. **Never delete.** Files only move to the Trash (`/api/trashjob`) or to a folder the user picks (`/api/movejob`), and both need a single-use Touch ID grant. Don't add any path that removes or moves files without that grant. Keep: nothing pre-selected, the user picks the file to keep, re-verify bytes before trashing a copy, never move the last copy, never overwrite on a move, record every move so Restore/Undo works.
4. **No personal data in the repo.** The user's folders go in `config/places.json` (ignored by Git). Never commit it, their file names, paths, history, logs or screenshots of their real files. Screenshots for docs must use invented sample files.
5. **Don't read file contents to "understand" the user's files.** The app works from names, sizes and dates. File bytes are read only to fingerprint possible copies (BLAKE2) and compare them. Don't look at photos.

## Build and install
```bash
./install.command          # creates config/places.json if missing, builds, signs ad-hoc, opens
```
The app copies `engine/server.py`, `web/index.html` and `config/places.json` into
`~/Library/Application Support/MacMap/runtime/` on launch, so after editing those files choose
**Mac Map → Restart** (no rebuild). Rebuild only when `app/main.swift` or `app/Info.plist` change
(running `./install.command` again does that).

If the user asks you to set up their places, look at the top level of their home folder (names only),
ask which folders matter, and write `config/places.json` following `config/places.example.json`.

## Test without the app
```bash
cd engine
MACMAP_CONFIG=../config/places.example.json MACMAP_DATA=/tmp/macmap-test MACMAP_APP_SECRET=test python3 server.py
# open http://127.0.0.1:8765
```
`MACMAP_DATA` keeps test data away from the real index. `MACMAP_APP_SECRET` lets you call
`/api/authgrant` with header `X-App-Secret: test` to simulate Touch ID in tests.

Automated checks (run these before every commit; CI runs them on macOS too):
```bash
python3 -m unittest discover -s tests -v          # engine: safety rules, copies/versions, restore, move, history
python3 tests/ui_layout.py webkit chromium        # interface: overlaps, clipping, sideways scroll, JS errors
```
The Mac Map window is WebKit, so check layout in WebKit, not only Chromium.

Also check by hand after any engine change:
- `python3 -c "import ast; ast.parse(open('engine/server.py').read())"`
- requests without the page token get 403; `/api/trashjob` without a grant gets 401
- a grant works once only
- a copy that differs by one byte is skipped
- Restore brings a moved file back

## Layout
- `engine/server.py` — index, search (+ `/api/groups`: copies and versions in a result, `base_name()` strips v2/(1)/copy/final), pins, Move to… (`dest_ok`, `move_job`), Spotlight content search, git status, sizes, duplicates
  (size → BLAKE2b → byte compare), clutter, Trash, restore, history, FSEvents change handling (`/api/changed`).
- `web/index.html` — the whole UI. Palettes are CSS variables at the top. The accent colour is used sparingly (about 10% of the screen).
- `app/main.swift` — window, Touch ID bridge (`window.webkit.messageHandlers.macmap`), FSEvents stream, engine process.
- `config/places.example.json` — every setting, documented.
- `docs/` — architecture, privacy and safety, customising, troubleshooting.
