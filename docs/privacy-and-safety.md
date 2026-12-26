# Privacy and safety

## What Mac Map reads
- **File and folder names, sizes and dates** in the folders you list in `config/places.json`.
- **Git status** of folders in your project folders (`git status`, run locally).
- **Words inside documents** only when you search, through macOS Spotlight, the same index Finder uses.
- **File bytes** only to fingerprint candidate duplicates (same size) and to re-check them before moving. In search, only files in your results that share a size are fingerprinted.

It does not open your photos to look at them, read your email or messages, or index anything outside the folders you choose.

## What leaves your Mac
Nothing. The engine binds to `127.0.0.1`. There is no update check, no analytics, no crash reporting, no AI service, and the page loads no remote fonts or scripts.

## Where your data lives
`~/Library/Application Support/MacMap/` and `~/Library/Logs/macmap*.log`. Delete them to erase everything Mac Map knows.

## What's in this repository
Code, docs and screenshots made from invented sample files. Your settings (`config/places.json`) are listed in `.gitignore`. If you fork and change things, keep it that way: don't commit your places, logs or real screenshots.

## Guard rails on moving files
| Guard | Where it's enforced |
|---|---|
| Nothing pre-selected | interface |
| Size + full BLAKE2b match to be listed | engine |
| Byte-by-byte check against the keeper right before moving | engine |
| Never moves the last copy | engine |
| Touch ID or Mac password, single-use 120-second grant | app + engine |
| Moves to the Trash only, records exact locations | engine |
| Restore from History | engine |
| Empty Trash needs Touch ID and a warning | app + engine |
| Cleaning from Search: you pick the file to keep; identical copies re-checked byte by byte | interface + engine |
| Move to…: Touch ID, never overwrites, only inside your home folder or drive (not Library or hidden folders), Undo | app + engine |

The engine refuses a move request without a grant (HTTP 401), even if someone calls the API directly.

## Permissions it asks for
- **Full Disk Access** — needed by macOS for any app to read Desktop, Documents and Downloads. You can remove it any time in System Settings.
- **Automation (Finder)** — only when you empty the Trash, so Finder does it the normal way.
