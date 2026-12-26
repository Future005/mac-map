# Architecture

Mac Map has three parts, all on your Mac.

```
Mac Map.app (Swift)                     engine/server.py (Python stdlib)
┌──────────────────────────┐   HTTP    ┌──────────────────────────────┐
│ NSWindow + WKWebView ────┼──────────▶│ GET  /            the page    │
│ Touch ID (LAContext)  ───┼─ secret ─▶│ POST /api/authgrant  grant    │
│ FSEvents stream       ───┼─ secret ─▶│ POST /api/changed    re-read  │
│ Dock + menu-bar items    │           │ GET  /api/*          data     │
└──────────────────────────┘           └──────────────────────────────┘
          127.0.0.1:8765 only. Nothing is reachable from other machines.
```

## Startup
1. The app copies the newest `server.py`, `index.html` and `places.json` from your clone (path saved by the installer in `Resources/source-path.txt`) or from inside the app into `~/Library/Application Support/MacMap/runtime/`.
2. It starts `/usr/bin/python3 runtime/server.py` with a random **app secret** in the environment (`MACMAP_APP_SECRET`). Only the app knows it.
3. When `/version` answers, the window loads the page. The engine puts a random **page token** into the page; every API call must send it in the `X-MacMap` header, and the Host header must be the local address. This blocks other websites from talking to the engine.

## The index
- `scan()` walks your search roots (skipping hidden folders, `node_modules`, caches and app bundles) and stores `[name, path, kind, size, modified, root]` rows in memory and in `index.json`.
- The external drive gets its own catalogue (`ssd_catalog.json`), so its files stay searchable while it's unplugged.
- Searching inside documents calls macOS Spotlight (`mdfind`) scoped to your roots.

## Staying fresh (FSEvents)
- The app asks the engine for the roots (`/api/roots`, app secret required) and opens an FSEvents stream on them.
- Change events are batched for two seconds and sent to `/api/changed` as folder paths, never file contents. The engine re-reads only those folders (or a whole subtree when macOS says `MustScanSubDirs`).
- The last event id is saved. On the next launch the stream replays everything that changed while Mac Map was closed, so the engine can skip the full scan when its index is under 7 days old. If macOS reports dropped events, the engine does a full scan instead.
- **Rescan** in the sidebar always does a full scan.

## Duplicates
1. Group files over 1 MB by exact size.
2. Hash each candidate with BLAKE2b (cached by path, size and modified time in `hashes.json`).
3. Group by folder pair; you choose which folder keeps its copy.
4. At the moment of moving, `same_bytes()` compares the copy against the one that stays, byte by byte. Any difference: skipped.

## Copies and versions in search
- `/api/groups` takes the same query as `/api/search` and looks only at the files in that result.
- Files sharing a size are fingerprinted (BLAKE2b, cached); same fingerprint = identical copies.
- `base_name()` strips version marks (`v2`, `(1)`, `copy`, `final`, dates) so `Resume_v2.pdf` and `Resume - final.pdf` group as versions of "resume".
- Each file is labelled newest / identical to N others / same size, different content / different content.
- Binning from a group sends `why: "copy"` (re-checked byte by byte against the kept file) or `why: "version"`, always with `keep`.

## Pins and Move to…
- Pins live in `pins.json`; pinned files get a large search boost and show on the Overview.
- `/api/movejob` needs a Touch ID grant, accepts destinations inside your home folder or drive only (`dest_ok`), never overwrites, and records the move in History so Undo puts things back.

## Moving to the Trash
- The page asks the app for approval (`window.webkit.messageHandlers.macmap.postMessage({type:"auth"})`).
- The app runs `LAContext.evaluatePolicy(.deviceOwnerAuthentication)` — Touch ID or your password.
- On success the app asks the engine for a **grant** using the app secret. The grant works once, for 120 seconds.
- `/api/trashjob` refuses without a valid grant (401). Files are moved into `~/.Trash` (or the drive's `.Trashes/<uid>`) and every original and Trash path is written to `history.json`, which is what makes Restore exact.
- Empty Trash also needs a grant, warns first, and uses Finder.

## Data files
All in `~/Library/Application Support/MacMap/` (override with `MACMAP_DATA`):

| File | What it holds |
|---|---|
| `index.json` | the file map |
| `sizes.json` | folder sizes |
| `hashes.json` | duplicate fingerprints cache |
| `cleanup.json` | last duplicate and clutter results |
| `history.json` | clean-ups and where each file went |
| `ssd_catalog.json` | offline list of the external drive |
| `runtime/` | the copies of engine, page and settings the app runs |

Log: `~/Library/Logs/macmap.log`.

## Environment variables (engine)
| Variable | Use |
|---|---|
| `MACMAP_CONFIG` | path to a places.json |
| `MACMAP_DATA` | data folder (use a temp folder for tests) |
| `MACMAP_PORT` | port, default 8765 |
| `MACMAP_APP_SECRET` | shared secret with the app |
| `MACMAP_WATCH` | `1` when the app will replay FSEvents, so the launch scan can be skipped |
| `MACMAP_ROOTS` / `MACMAP_SSD` | override roots or drive path (JSON / path) |
