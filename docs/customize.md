# Customising Mac Map

Everything personal lives in `config/places.json`. It's created from `places.example.json` the first time you run the installer and is ignored by Git. After editing, choose **Mac Map → Restart**.

## Options

### `search_roots`
Folders to map and search. `label` is what the filters and paths show.
```json
"search_roots": [
  {"label": "Desktop", "path": "~/Desktop"},
  {"label": "Clients", "path": "~/Documents/Clients"}
]
```
Default when missing: Desktop, Documents, Downloads, Pictures, Movies.

### `project_folders`
Folders whose sub-folders are code projects. They feed "Where you left off", the Projects page and project-clutter finding.
```json
"project_folders": ["~/Developer", "~/Desktop/projects"]
```

### `external_drive` (optional)
```json
"external_drive": {"label": "Backup drive", "path": "/Volumes/Backup"}
```
Adds the drive to search, keeps an offline catalogue, shows its free space and a "plug in" hint when it's away. Leave it out if you don't use one.

### `places`
Your own labelled map on the Places page.
```json
"places": [
  {"title": "Photos", "items": [
    {"title": "Family archive", "path": "/Volumes/Backup/Family", "description": "Scans and originals", "only_copy": true}
  ]}
]
```
- `only_copy: true` shows **only copy · keep a backup** on that row. Use it for folders that exist in one place only, such as originals you moved to an external drive.

### `history_seed` (optional)
Entries shown in History before Mac Map has recorded any clean-ups, e.g. work you did by hand:
```json
"history_seed": [{"t": 1767225600, "what": "Moved old videos to the backup drive", "bytes": 120000000000, "kind": "moved to SSD", "source": "by hand"}]
```

## Changing the look
Palettes are CSS variables at the top of `web/index.html` (`--bg`, `--t1`, `--accent` …), one block for light and one for dark. Keep the accent rare: the active nav marker, checkboxes, the chart line and the free-space bar.

## Changing the port
Set `MACMAP_PORT` for the engine and `port` in `app/main.swift`, then run the installer again.
