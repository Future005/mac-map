# Changelog

## 5.4
- **Download and run.** A ready-made, universal Mac Map.app in a DMG on the Releases page: no Python, Xcode, git or Terminal needed. Built and published by GitHub Actions from this repo.
- **Welcome screen on first launch** explains what gets mapped and that macOS will ask for folder access; mapping starts when you press Start.
- Folder-access prompts now say why Mac Map asks. "Quit & reopen Mac Map" button after turning on Full Disk Access.
- Mac Map › Edit Settings… opens your settings file.
- Never calls git on Macs without Apple's developer tools (which would pop up an installer).

## 5.3
- Fixed: long History entries overlapped the row above in the Mac Map window (WebKit).
- Fixed: folder names in Clean-up "See files" now wrap instead of running off the side.
- Search rows have Pin, Move to… and Show in Finder on hover, so they work at every window size (the preview panel hides on narrow windows).
- "Tick extra identical copies" now works for every set of identical files in a group, keeping one of each, and each binned copy is checked against the copy that stays.
- New automated checks on every push (GitHub Actions, macOS): the Swift app must compile, engine safety tests, and an interface layout scan of every screen and dialog in WebKit and Chromium, light and dark, at three window sizes.

## 5.2
- **History you can open.** Click any clean-up to see every file, where it came from, which copy was kept, and where it is now (in the Trash, back in place, gone, or on an unplugged drive).
- **Restore asks first** and lists the folders files go back to; afterwards it shows exactly where they went and what couldn't come back, and why.
- Restored duplicates show up in Clean-up again right away; binning copies from Search lowers the count too.
- Per batch: **Delete for good** (only that batch's files still in the Trash, Touch ID), **Move to Trash again** for a restored batch, and **Remove from History**.
- Clean-ups of more than 2,000 files are no longer cut short.

## 5.1
- **Copies and versions in search.** Identical copies in your results are grouped into one row with every folder listed. Files that look like versions (v1, v2, (1), copy, final…) are grouped and Mac Map asks whether they're the same file or different versions, marking which are byte-for-byte identical, newer, or different. Keep one, bin the rest (Touch ID, Restore).
- **Pin** results: pinned files come first in search and appear on the Overview.
- **Move to…** a Place or any folder (native folder picker). Needs Touch ID, never overwrites, Undo from History.

## 5.0 — first public release
- Settings moved to `config/places.json` (private, ignored by Git) with a documented example. No folder names are built in.
- Watches folders with macOS FSEvents. Changes are applied in place, and the app replays every change since it last ran instead of rescanning on launch. Results of the duplicate and clutter checks are kept between launches.
- "Only copy · keep a backup" tag for places that exist in one place only, and a gentle reminder on the external-drive line.
- **Select all** for duplicates and project folders: one click ticks every group (each keeps its chosen folder's copy); partial selections show as a dash.
- Installer works from wherever you clone the repo and checks for the Command Line Tools and Python.

## 4.0
- Touch ID or Mac password required for Move to Trash and Empty Trash, enforced by the engine with single-use grants.
- Byte-by-byte re-check just before moving; the last copy never moves.
- History with exact Trash locations and one-click Restore.
- Duplicates grouped by folder pair; you choose which folder keeps its copy. Nothing pre-selected.
- New Paper (light) and Slate (dark) palettes; native window.

## 3.0
- Native macOS app with Dock and menu-bar icons, Full Disk Access setup card.
- Move to Trash with progress, completion screen and space-freed history.

## 2.0
- Search inside documents (Spotlight), previews, "Where you left off" with git status, storage health.
- Offline catalogue of an external drive; duplicates and project-clutter finder.

## 1.0
- Read-only map and search of your main folders.
