# Mac Map

**A calm, offline map of everything on your Mac.** Find any file in a second, pick up the project you left yesterday, see where your disk space went, and clear out true duplicates safely, with Touch ID and an undo button.

It runs only on your Mac. **Nothing goes out. No AI. No account. No telemetry.**

### ⬇️ [Download Mac Map for macOS](https://github.com/Future005/mac-map/releases/latest/download/Mac-Map.dmg)

One app for Apple Silicon and Intel Macs, macOS 12 or newer. Nothing else to install: no Python, no Xcode, no Terminal.

**First launch (once):** open the DMG and drag Mac Map into Applications. Open it, and when macOS says it "could not verify" the app, click **Done**, then go to **System Settings → Privacy & Security → Open Anyway**. ([Why?](#why-does-macos-warn-me)) Press **Start mapping** and click **Allow** when macOS asks about your folders.

![Mac Map overview](docs/screenshots/overview.png)

> Every screenshot here uses invented sample files. This repo contains **no personal data**: no file names, folders, history or settings from anyone's Mac. Your own setup lives in `config/places.json`, which Git ignores.

---

## Why it exists

Finder shows one folder at a time. Spotlight finds a file but doesn't tell you the story: what's taking space, which copy of a photo is the duplicate, which project still has unsaved work, what's only on your external drive. Mac Map puts all of that on one quiet screen and answers three questions:

1. **How much space is free**, and what's using it?
2. **What's worth doing** right now (one suggestion, not twenty)?
3. **Where did I leave off**?

## What it does

| | |
|---|---|
| **Search** | Type one word: it checks file and folder names, plus the words *inside* your PDFs and documents (through macOS Spotlight). Filters for docs, images, code and more. Previews. Press ⌘K from anywhere. |
| **Copies and versions, right in search** | Identical copies are grouped into one row ("5 identical copies") with every folder listed. Files that look like versions (`v2`, `(1)`, `copy`, `final`…) are grouped too, and Mac Map asks: *same file, or different versions?* It shows which ones are byte-for-byte identical, which are newer, and lets you keep one and bin the rest. |
| **Pin** | Pin any result to find it again: pinned files come first in search and sit on the Overview. Pins follow a file when you move it. |
| **Move to…** | Move a file or a ticked group into one of your Places or any folder you pick. Never overwrites, asks for Touch ID, and Undo puts it back. |
| **Where you left off** | Your code projects, most recent first, with git status: unsaved changes, not pushed, last edited. Open in Cursor, VS Code, Terminal or Finder. |
| **Storage** | Free space, what's using it (photos, projects, downloads…), and your external drive's free space. |
| **Duplicates** | Finds files that are *byte-for-byte* identical, grouped by folder pair so you decide which folder keeps its copy. |
| **Project clutter** | `node_modules`, `.venv`, build folders you can delete and rebuild any time. |
| **Places** | Your own labelled map of where things live, from `config/places.json`. Folders that exist only on an external drive carry a gentle "only copy, keep a backup" tag. |
| **External drive catalogue** | Search files on your drive even when it's unplugged. |
| **History and restore** | Every clean-up is recorded with its exact Trash location. Open any entry to see each file, where it came from and where it is now. Restore asks first, then shows exactly which folders things went back to. Delete a batch for good, move a restored batch to the Trash again, or remove the record. |
| **Stays fresh** | Watches your folders with macOS FSEvents, so it updates in place instead of rescanning on every launch. |
| **Light and dark** | "Paper" and "Slate" palettes follow your system setting. |

![Copies and versions grouped in search](docs/screenshots/copies-and-versions.png)

<table><tr>
<td><img src="docs/screenshots/search.png" alt="Search"></td>
<td><img src="docs/screenshots/cleanup.png" alt="Clean-up"></td>
</tr><tr>
<td><img src="docs/screenshots/places.png" alt="Places"></td>
<td><img src="docs/screenshots/overview-dark.png" alt="Dark mode"></td>
</tr></table>

## Privacy, in plain words

- **Offline.** The engine listens on `127.0.0.1` only. It makes no network requests, and nothing in the code can reach the internet. You can check: `grep -rnE "urllib.request|socket|requests|https?://" engine/ web/` finds only the local address. The interface loads no fonts, scripts or images from the web.
- **No AI.** No model, no API key, no cloud service. It's plain Python and Swift.
- **Reads names, not contents.** It reads file names, sizes and dates to build the map. The only time it looks inside a file is when *you* search inside documents (macOS Spotlight does that, as it already does in Finder) or when it compares two candidate duplicates byte by byte.
- **Doesn't look at your photos.** Images are matched by name, size and exact bytes, never by what's in them.
- **Your data stays on your Mac** in `~/Library/Application Support/MacMap`. Delete that folder and it's gone.
- **Nothing in this repo came from a real Mac.** Your folders go into `config/places.json`, which is in `.gitignore`.

More detail: [docs/privacy-and-safety.md](docs/privacy-and-safety.md).

## Safety: how it avoids deleting the wrong thing

Mac Map never deletes anything. It only **moves files to the Trash**, and only when you ask.

1. **Nothing is pre-selected.** You tick what goes, group by group or everything at once with **Select all**. In search, you always pick the file to keep first.
2. **Proof before you choose.** Duplicates must match on size, then on a full BLAKE2 fingerprint of every byte.
3. **Checked again just before moving.** Each copy is compared byte by byte with the copy that stays. If anything changed, it's skipped.
4. **The last copy never moves.**
5. **Touch ID or your Mac password** is required, enforced by the engine itself, not just the button. Someone sitting at your unlocked Mac can browse, but can't clear anything.
6. **Restore** puts every file back from History until you empty the Trash. Emptying the Trash asks for Touch ID again and warns you first.
7. **Moving files** (Move to…) also needs Touch ID, never overwrites (a clash becomes "name 2"), stays inside your home folder or drive, and can be undone from History.

<img src="docs/screenshots/done.png" alt="Moved to Trash, with Restore" width="640">

## Install

**Most people:** [download the DMG](https://github.com/Future005/mac-map/releases/latest/download/Mac-Map.dmg) (see the top of this page). The rest of this section is for building it yourself from source.

### Why does macOS warn me?

Apple shows "could not verify… free of malware" for apps that aren't registered in its paid developer programme ($99 a year). Mac Map is free and open source, built by GitHub's machines from the code in this repo (see [the release workflow](.github/workflows/release.yml)), and every release lists the DMG's SHA-256 so you can check your download. You approve it once in **Privacy & Security → Open Anyway**; on macOS 14 or earlier, right-click the app → **Open** works too. Prefer Terminal? `xattr -dr com.apple.quarantine "/Applications/Mac Map.app"` does the same.

### Build from source

**You need:** macOS 12 or newer and Apple's free Command Line Tools (Swift and Python 3). The installer offers to install them if they're missing. (The downloadable app needs none of this.)

```bash
git clone https://github.com/Future005/mac-map.git
cd mac-map
./install.command
```

Or double-click `install.command` in Finder. It:

1. creates your private `config/places.json` from the example,
2. builds the app with `swiftc` on your Mac (about a minute the first time),
3. signs it locally (ad-hoc) and puts it in `~/Applications/Mac Map.app`,
4. opens it.

**First launch:** Mac Map shows a four-step card to turn on **Full Disk Access** (System Settings → Privacy & Security → Full Disk Access → Mac Map), with a button that opens the right page. macOS needs this before any app can read Desktop, Documents and Downloads.

> If your clone is inside Desktop or Documents, Terminal itself may need Full Disk Access to run the installer. The installer tells you if so.

### Build it with Claude Code

Prefer to have an assistant do it? Open the folder in Claude Code and say:

> Build and install Mac Map on this Mac. Set up config/places.json for my folders.

[`CLAUDE.md`](CLAUDE.md) tells it how the project fits together, what it must never do (no network, no deleting without Touch ID, no personal data in commits), and how to test. See [docs/build-with-claude-code.md](docs/build-with-claude-code.md) for prompts that customise it.

## Make it yours

Edit `config/places.json`, then choose **Mac Map → Restart**:

```json
{
  "search_roots": [{"label": "Documents", "path": "~/Documents"}],
  "project_folders": ["~/Developer"],
  "external_drive": {"label": "Backup drive", "path": "/Volumes/Backup"},
  "places": [
    {"title": "Work", "items": [
      {"title": "Clients", "path": "~/Documents/Clients", "description": "One folder per client"}
    ]}
  ]
}
```

All options: [docs/customize.md](docs/customize.md).

## How it works

```
┌──────────────── Mac Map.app (Swift) ────────────────┐
│  Window (WKWebView)   Touch ID (LocalAuthentication) │
│  FSEvents watcher     Dock + menu bar                │
└──────────┬───────────────────────────────────────────┘
           │ http://127.0.0.1:8765   (never leaves the Mac)
┌──────────▼────────── engine/server.py ──────────────┐
│ Python standard library only. Index, search,         │
│ Spotlight, git status, sizes, duplicates, Trash,     │
│ restore, history.                                    │
└──────────────────────────────────────────────────────┘
```

- `app/main.swift` is the native shell: its window, Touch ID, the folder watcher, Dock and menu-bar icons.
- `engine/server.py` is the local engine. No pip packages.
- `web/index.html` is the whole interface: one file, no frameworks, no build step.

More: [docs/architecture.md](docs/architecture.md).

## Repository layout

```
mac-map/
├── install.command          build + install on your Mac
├── app/                     Swift app: main.swift, Info.plist, icon
├── engine/server.py         local engine (Python standard library)
├── web/index.html           the interface
├── config/
│   └── places.example.json  copy → places.json (ignored by Git)
├── docs/                    architecture, privacy, customising, troubleshooting
├── CLAUDE.md                instructions for Claude Code
└── CHANGELOG.md
```

## Checks

Every push runs on a Mac in GitHub Actions: the Swift app must compile, the engine tests must pass (Touch ID required for every destructive call, single-use approvals, the last copy never moves, tampered copies are skipped, restore and undo work, moves never overwrite), and an interface scan looks at every screen and dialog in WebKit and Chromium, light and dark, at three window sizes. Run them yourself with `python3 -m unittest discover -s tests` and `python3 tests/ui_layout.py`.

## Uninstall

1. Quit Mac Map.
2. Delete `~/Applications/Mac Map.app`.
3. Delete `~/Library/Application Support/MacMap` (the index and history) and `~/Library/Logs/macmap*.log`.
4. Remove Mac Map from System Settings → Privacy & Security → Full Disk Access.

## FAQ

**Does it upload anything?** No. There is no code that makes outbound connections.

**Why a local server instead of a pure Swift app?** Python's standard library makes the engine easy to read, change and test. The server binds to `127.0.0.1`, checks a random per-launch token on every request, and destructive actions need a single-use Touch ID grant from the app.

**Will it touch my photos library?** It lists files; it doesn't open or edit Photos libraries (`.photoslibrary` is treated as one item).

**Intel or Apple silicon?** Both. It builds from source on your machine.

More: [docs/troubleshooting.md](docs/troubleshooting.md).

## Credits

- Interface design follows [unslop](https://github.com/heydamir/unslop) by Damir Sokolovsky (@heydamir), CC BY 4.0.
- Code: MIT licence. See [LICENSE](LICENSE).
