#!/usr/bin/env python3
"""Mac Map engine.

A small local server that powers the Mac Map window. It runs only on this Mac
(127.0.0.1), uses only the Python standard library, and never sends anything over
the network. It reads file names, sizes and dates to build a searchable map.
Files are only ever moved to the Trash when you ask, after Touch ID, and can be
restored from History until the Trash is emptied.
"""
import hashlib, http.server, json, os, re, secrets, shutil, subprocess, sys, tempfile, threading, time, urllib.parse
VERSION = "5.4"
APP_SECRET = os.environ.get("MACMAP_APP_SECRET", "")
RUNNER = os.environ.get("MACMAP_RUNNER", "Terminal")

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
PORT = int(os.environ.get("MACMAP_PORT", "8765"))
TOKEN = secrets.token_hex(16)
def _find_config():
    for p in [os.environ.get("MACMAP_CONFIG", ""), os.path.join(HERE, "places.json"),
              os.path.join(HERE, "..", "config", "places.json"), os.path.join(HERE, "places.example.json"),
              os.path.join(HERE, "..", "config", "places.example.json")]:
        if p and os.path.isfile(p): return p
    return None
CONFIG_PATH = _find_config()
try: CFG = json.load(open(CONFIG_PATH)) if CONFIG_PATH else {}
except Exception: CFG = {}
X = lambda p: os.path.abspath(os.path.expanduser(p))
_drive = CFG.get("external_drive") or {}
SSD = X(os.environ.get("MACMAP_SSD", _drive.get("path", "/Volumes/__none__")))
DRIVE_LABEL = _drive.get("label", "External drive")
ROOTS = json.loads(os.environ["MACMAP_ROOTS"]) if "MACMAP_ROOTS" in os.environ else (
    [[r["label"], X(r["path"])] for r in CFG.get("search_roots", [])] or
    [[n, os.path.join(HOME, n)] for n in ["Desktop", "Documents", "Downloads", "Pictures", "Movies"]])
if _drive.get("path") and not any(r[1] == SSD for r in ROOTS): ROOTS.append([DRIVE_LABEL, SSD])
PROJECT_DIRS = [X(p) for p in CFG.get("project_folders", ["~/Desktop/projects", "~/dev", "~/Developer"])]
SKIP = {"node_modules", "venv", ".venv", "env", ".git", ".next", "__pycache__", "dist", "build",
        ".turbo", ".cache", "site-packages", ".idea", ".vscode", "Library", ".Spotlight-V100",
        ".fseventsd", ".Trashes", "__MACOSX", ".DocumentRevisions-V100", ".TemporaryItems"}
KIND = {
    "doc": {".pdf", ".doc", ".docx", ".pages", ".txt", ".md", ".rtf", ".epub", ".mobi", ".html", ".htm", ".mindnode", ".excalidraw"},
    "image": {".png", ".jpg", ".jpeg", ".heic", ".webp", ".gif", ".svg", ".avif", ".tif", ".tiff", ".bmp", ".psd", ".ai", ".cdr"},
    "video": {".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi"},
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".flac"},
    "data": {".csv", ".xlsx", ".xls", ".numbers", ".json", ".tsv", ".sql", ".ods"},
    "slides": {".ppt", ".pptx", ".key"},
    "code": {".py", ".js", ".ts", ".tsx", ".jsx", ".ipynb", ".sh", ".command", ".css", ".php", ".go", ".rs", ".java"},
    "archive": {".zip", ".rar", ".7z", ".tar", ".gz", ".dmg"},
}
PACKAGES = (".photoslibrary", ".app", ".bundle", ".theater", ".fcpbundle", ".imovielibrary", ".lrdata", ".lrcat-data",
            ".framework", ".xcodeproj", ".xcworkspace", ".pkg", ".rtfd", ".musiclibrary", ".tvlibrary", ".plugin", ".kext",
            ".photolibrary", ".aplibrary", ".band", ".logicx", ".dSYM")
PKG_NAMES = {"Photo Booth Library", "Photos Library"}
def is_pkg(n): return n.endswith(PACKAGES) or n in PKG_NAMES

def kind_of(name, is_dir):
    if is_dir: return "folder"
    e = os.path.splitext(name)[1].lower()
    for k, v in KIND.items():
        if e in v: return k
    return "other"

INDEX = []          # [name_lower, name, path, kind, size, mtime, root]
APPDATA = os.environ.get("MACMAP_DATA", os.path.join(HOME, "Library", "Application Support", "MacMap"))
CATALOG = os.path.join(APPDATA, "ssd_catalog.json")
OFFLINE = DRIVE_LABEL + " (offline)"
STATE = {"scanned_at": 0, "count": 0, "scanning": False, "denied": []}
LOCK = threading.Lock()
MAX_ENTRIES = 250000

INDEX_FILE = os.path.join(APPDATA, "index.json")
HASH_FILE = os.path.join(APPDATA, "hashes.json")
SIZES_FILE = os.path.join(APPDATA, "sizes.json")
def _save_json(path, obj):
    try:
        os.makedirs(APPDATA, exist_ok=True); json.dump(obj, open(path + ".tmp", "w")); os.replace(path + ".tmp", path)
    except Exception: pass
CLEAN_FILE = os.path.join(APPDATA, "cleanup.json")
def save_cleanup():
    _save_json(CLEAN_FILE, {"dups": {k: DUPS[k] for k in ("at", "groups", "wasted")}, "clutter": {k: CLUT[k] for k in ("at", "items", "total")}})
def load_cached():
    """Show the last scan straight away while a fresh one runs."""
    try:
        d = json.load(open(INDEX_FILE))
        with LOCK: INDEX[:] = d["entries"]
        STATE.update(scanned_at=d["at"], count=len(d["entries"]), cached=True)
    except Exception: pass
    try:
        d = json.load(open(SIZES_FILE)); SIZES.update(at=d["at"], items=d["items"])
    except Exception: pass
    try:
        d = json.load(open(CLEAN_FILE)); DUPS.update(d["dups"]); CLUT.update(d["clutter"])
    except Exception: pass
def scan():
    STATE["scanning"] = True
    out = []; denied = []
    for label, root in ROOTS:
        if not os.path.isdir(root): continue
        try: os.listdir(root)
        except PermissionError:
            denied.append(label); continue
        for r, ds, fs in os.walk(root):
            pk = [d for d in ds if is_pkg(d)]
            ds[:] = [d for d in ds if d not in SKIP and not d.startswith(".") and not is_pkg(d)]
            for d in pk:
                p = os.path.join(r, d)
                try: st = os.stat(p)
                except OSError: continue
                out.append([d.lower(), d, p, "other", 0, st.st_mtime, label])
            for d in ds:
                p = os.path.join(r, d)
                try: st = os.stat(p)
                except OSError: continue
                out.append([d.lower(), d, p, "folder", 0, st.st_mtime, label])
            for f in fs:
                if f.startswith(".") or f.endswith(".part"): continue
                p = os.path.join(r, f)
                try: st = os.lstat(p)
                except OSError: continue
                out.append([f.lower(), f, p, kind_of(f, False), st.st_size, st.st_mtime, label])
            if len(out) > MAX_ENTRIES: break
    ssd_label = next((l for l, r in ROOTS if r == SSD), None)
    if ssd_label:
        if os.path.isdir(SSD):
            try:
                os.makedirs(APPDATA, exist_ok=True)
                json.dump({"saved": time.time(), "entries": [e for e in out if e[6] == ssd_label]}, open(CATALOG + ".tmp", "w"))
                os.replace(CATALOG + ".tmp", CATALOG)
            except Exception: pass
        else:
            try:
                cat = json.load(open(CATALOG))
                out += [e[:6] + [OFFLINE] for e in cat.get("entries", [])]
                STATE["catalog_saved"] = cat.get("saved")
            except Exception: pass
    with LOCK:
        INDEX[:] = out
        STATE.update(scanned_at=time.time(), count=len(out), scanning=False, denied=denied, cached=False)
    if not denied: _save_json(INDEX_FILE, {"at": STATE["scanned_at"], "entries": out})
    CONT["data"] = None
    threading.Thread(target=sizes_job, daemon=True).start()

def score(q, name):
    if not q: return 0
    if name == q: return 1000
    i = name.find(q)
    if i == 0: return 800 - len(name)
    if i > 0:
        return (700 if not name[i - 1].isalnum() else 500) - len(name)
    words = q.split()
    if len(words) > 1 and all(w in name for w in words): return 400 - len(name)
    # fuzzy: all letters of the query appear in order (handles small typos/abbreviations)
    j = 0; first = last = -1
    for k, ch in enumerate(name):
        if j < len(q) and ch == q[j]:
            if first < 0: first = k
            last = k; j += 1
    if j == len(q) and len(q) >= 3 and (last - first + 1) <= len(q) + 3:
        return 100 - len(name) // 4
    return -1

def search(q, kind=None, root=None, days=None, limit=80):
    q = q.strip().lower()
    now = time.time(); strong = []; fuzzy = []
    with LOCK: data = list(INDEX)
    for e in data:
        if kind and kind != "all" and e[3] != kind: continue
        if root and root != "all" and e[6] != root and not (e[6] == OFFLINE and root == DRIVE_LABEL): continue
        if days and now - e[5] > days * 86400: continue
        if not q:
            strong.append((e[5], e)); continue
        s = score(q, e[0])
        if s < 0: continue
        s -= e[2].count(os.sep) * 2          # shallower = more likely what you want
        if e[2] in PINS: s += 2000            # pinned files come first
        if e[3] == "folder": s += 30
        (strong if s >= 150 else fuzzy).append((s, e))
    strong.sort(key=lambda x: -x[0])
    if q and len(strong) < 12 and len(q) >= 4:
        fuzzy.sort(key=lambda x: -x[0]); strong += fuzzy[:20]
    return [entry(e) for _, e in strong[:limit]]

def entry(e):
    p = e[2]
    return {"name": e[1], "path": p, "kind": e[3], "size": e[4], "mtime": e[5], "root": e[6], "offline": e[6] == OFFLINE,
            "parent": pretty(os.path.dirname(p)), "pinned": p in PINS}

def pretty(p):
    return p.replace(HOME, "~", 1) if p.startswith(HOME) else p

def project_info(path):
    info = {"type": "Folder", "env": None, "run": None}
    try: names = set(os.listdir(path))
    except OSError: return info
    if "package.json" in names:
        info["type"] = "Next.js" if any(n.startswith("next.config") for n in names) else "Node / JavaScript"
        info["env"] = "node_modules" in names
        try:
            scr = json.load(open(os.path.join(path, "package.json"))).get("scripts", {})
            info["run"] = "npm run dev" if "dev" in scr else ("npm start" if "start" in scr else "npm install")
        except Exception: info["run"] = "npm install"
    elif names & {"requirements.txt", "pyproject.toml", "setup.py"} or any(n.endswith(".py") for n in names) or names & {"venv", ".venv"}:
        info["type"] = "Python"
        info["env"] = bool(names & {"venv", ".venv", "env"})
        main = next((m for m in ["app.py", "main.py", "streamlit_app.py", "server.py", "run.py"] if m in names), None)
        act = "source venv/bin/activate && " if "venv" in names else ("source .venv/bin/activate && " if ".venv" in names else "")
        if main:
            info["run"] = act + ("streamlit run " if "streamlit" in open(os.path.join(path, main), errors="ignore").read(4000) else "python3 ") + main
        elif "requirements.txt" in names:
            info["run"] = "python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt"
    elif any(n.endswith(".php") for n in names) or "wp-config-sample.php" in names:
        info["type"] = "PHP / WordPress"
    elif any(n.endswith((".html", ".htm")) for n in names):
        info["type"] = "Web page"
    return info

def latest_mtime(path, depth=2):
    best = 0
    try:
        for r, ds, fs in os.walk(path):
            ds[:] = [d for d in ds if d not in SKIP and not d.startswith(".")]
            if r[len(path):].count(os.sep) >= depth: ds[:] = []
            for f in fs:
                try: best = max(best, os.path.getmtime(os.path.join(r, f)))
                except OSError: pass
    except OSError: pass
    return best

MARKERS = {"package.json", "requirements.txt", "pyproject.toml", "setup.py", "manage.py"}
def subprojects(path):
    subs = []
    try:
        for n in sorted(os.listdir(path), key=str.lower):
            p = os.path.join(path, n)
            if n.startswith(".") or n in SKIP or not os.path.isdir(p): continue
            try: names = set(os.listdir(p))
            except OSError: continue
            if names & MARKERS or names & {"venv", ".venv", "node_modules"}: subs.append(n)
    except OSError: pass
    return subs

def projects():
    out = []
    for base in PROJECT_DIRS:
        if not os.path.isdir(base): continue
        for n in sorted(os.listdir(base), key=str.lower):
            p = os.path.join(base, n)
            if n.startswith(".") or not os.path.isdir(p) or n == "mac-map": continue
            i = project_info(p)
            subs = subprojects(p)
            if subs and (i["type"] in ("Folder", "Web page") or not i["run"]):
                i["type"] = f"{len(subs)} projects inside" if len(subs) > 1 else i["type"]
            out.append({"name": n, "path": p, "where": pretty(base), "mtime": latest_mtime(p), "subs": subs, **i})
    return out

def sections():
    cfg = {"sections": json.loads(json.dumps(CFG.get("places", [])))}
    ssd_on = os.path.isdir(SSD)
    for sec in cfg.get("sections", []):
        items = []
        for it in sec.get("items", []):
            p = os.path.expanduser(it["path"])
            on_ssd = p.startswith(SSD)
            exists = os.path.exists(p)
            if not exists and not on_ssd: continue
            n = None
            if exists:
                try: n = sum(1 for _ in os.scandir(p)) if os.path.isdir(p) else None
                except OSError: n = None
            items.append({**it, "path": p, "exists": exists, "on_ssd": on_ssd, "items": n, "only_copy": bool(it.get("only_copy"))})
        sec["items"] = items
    cfg["ssd_connected"] = ssd_on; cfg["drive_label"] = DRIVE_LABEL
    return cfg

def recent(limit=24):
    with LOCK: data = [e for e in INDEX if e[3] != "folder" and e[6] not in (DRIVE_LABEL, OFFLINE)]
    data.sort(key=lambda e: -e[5])
    return [entry(e) for e in data[:limit]]

def allowed(path):
    rp = os.path.realpath(path)
    for _, root in ROOTS:
        rr = os.path.realpath(root)
        if rp == rr or rp.startswith(rr + os.sep): return True
    return False

def do_action(path, action):
    if not allowed(path): return False, "That location isn't part of Mac Map."
    if not os.path.exists(path): return False, "Not found. If it's on " + DRIVE_LABEL + ", plug it in."
    if sys.platform != "darwin": return True, f"(test mode) would {action}: {path}"
    cmds = {
        "open": ["open", path],
        "reveal": ["open", "-R", path],
        "cursor": ["open", "-a", "Cursor", path],
        "vscode": ["open", "-a", "Visual Studio Code", path],
        "terminal": ["open", "-a", "Terminal", path if os.path.isdir(path) else os.path.dirname(path)],
    }
    if action == "run":
        info = project_info(path)
        if not info.get("run"): return False, "No run command found for this project."
        osa = ['on run argv', 'tell application "Terminal"', 'activate',
               'do script "cd " & quoted form of (item 1 of argv) & " && " & (item 2 of argv)', 'end tell', 'end run']
        args = ["osascript"] + sum([["-e", l] for l in osa], []) + [path, info["run"]]
        r = subprocess.run(args, capture_output=True, text=True)
        return (r.returncode == 0), (r.stderr.strip() or "ok")
    if action not in cmds: return False, "Unknown action."
    r = subprocess.run(cmds[action], capture_output=True, text=True)
    if r.returncode != 0:
        msg = r.stderr.strip() or "Couldn't open it."
        if action in ("cursor", "vscode") and "Unable to find application" in msg:
            msg = ("Cursor" if action == "cursor" else "VS Code") + " isn't installed."
        return False, msg
    return True, "ok"


# ---------- 1. Search inside files (Spotlight) ----------
def content_search(q, limit=60):
    q = q.strip()
    if len(q) < 3: return []
    if not shutil.which("mdfind"): return []
    seen = set(); out = []
    for label, root in ROOTS:
        if not os.path.isdir(root): continue
        try:
            r = subprocess.run(["mdfind", "-onlyin", root, q], capture_output=True, text=True, timeout=5)
        except Exception: continue
        for p in r.stdout.splitlines():
            if p in seen: continue
            parts = set(p.split(os.sep))
            if parts & SKIP or any(x.startswith(".") for x in p[len(root):].split(os.sep) if x): continue
            try: st = os.stat(p)
            except OSError: continue
            if os.path.isdir(p): continue
            seen.add(p)
            n = os.path.basename(p)
            out.append(entry([n.lower(), n, p, kind_of(n, False), st.st_size, st.st_mtime, label]))
            if len(out) >= limit: return out
    return out

# ---------- 2. Previews (Quick Look thumbnails) ----------
THUMBS = os.path.join(HOME, "Library", "Caches", "macmap-thumbs")
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}
def thumbnail(path, size=480):
    st = os.stat(path)
    key = hashlib.sha1(f"{path}|{st.st_mtime}|{st.st_size}|{size}".encode()).hexdigest()
    try:
        os.makedirs(THUMBS, exist_ok=True); cached = os.path.join(THUMBS, key + ".png")
    except OSError:
        cached = None
    if cached and os.path.exists(cached): return cached, "image/png"
    if cached and shutil.which("qlmanage"):
        tmp = tempfile.mkdtemp(prefix="macmap")
        try:
            subprocess.run(["qlmanage", "-t", "-s", str(size), "-o", tmp, path], capture_output=True, timeout=10)
            made = [f for f in os.listdir(tmp) if f.endswith(".png")]
            if made:
                shutil.move(os.path.join(tmp, made[0]), cached); return cached, "image/png"
        except Exception: pass
        finally: shutil.rmtree(tmp, ignore_errors=True)
    ext = os.path.splitext(path)[1].lower()
    if ext in IMG_EXT and st.st_size < 15_000_000:
        return path, {".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}.get(ext, "image/" + ext[1:])
    return None, None

# ---------- 3. Pick up where you left off ----------
_DEVTOOLS = None
def have_git():
    """True only when a real git is installed. On a Mac without Apple's developer tools, /usr/bin/git is a stub
    that pops up an installer, so never call it there."""
    global _DEVTOOLS
    if _DEVTOOLS is None:
        if sys.platform != "darwin": _DEVTOOLS = bool(shutil.which("git"))
        else:
            dev = ""
            try: dev = subprocess.run(["/usr/bin/xcode-select", "-p"], capture_output=True, text=True, timeout=3).stdout.strip()
            except Exception: pass
            real = [p for p in ("/opt/homebrew/bin/git", "/usr/local/bin/git") if os.path.exists(p)]
            _DEVTOOLS = bool(real) or bool(dev and os.path.exists(os.path.join(dev, "usr", "bin", "git")))
    return _DEVTOOLS
def git_info(path):
    if not have_git() or not os.path.exists(os.path.join(path, ".git")): return None
    def g(*a):
        try:
            r = subprocess.run(["git", "-C", path, *a], capture_output=True, text=True, timeout=3)
            return r.stdout.strip() if r.returncode == 0 else None
        except Exception: return None
    branch = g("rev-parse", "--abbrev-ref", "HEAD")
    changes = g("status", "--porcelain")
    upstream = g("rev-parse", "--abbrev-ref", "@{u}")
    remotes = g("remote")
    ahead = g("rev-list", "--count", "@{u}..HEAD") if upstream else None
    last = g("log", "-1", "--format=%ct|%s")
    lt, ls_ = (last.split("|", 1) + [""])[:2] if last else (None, "")
    return {"branch": branch, "changes": len(changes.splitlines()) if changes else 0,
            "remote": bool(remotes), "tracking": bool(upstream), "ahead": int(ahead) if ahead and ahead.isdigit() else 0,
            "last_commit": float(lt) if lt and lt.isdigit() else None, "last_msg": ls_[:80]}

CONT = {"at": 0, "data": None}
def continue_data():
    if CONT["data"] and time.time() - CONT["at"] < 60: return CONT["data"]
    cands = []
    for base in PROJECT_DIRS:
        if not os.path.isdir(base): continue
        for n in os.listdir(base):
            p = os.path.join(base, n)
            if n.startswith(".") or n == "mac-map" or not os.path.isdir(p): continue
            subs = subprojects(p)
            for sp in ([os.path.join(p, s) for s in subs] if subs else [p]):
                cands.append((latest_mtime(sp, 3), sp, os.path.basename(sp), "" if sp == p else n))
    cands.sort(reverse=True)
    projs = []
    for mt, p, label, group in cands[:4]:
        info = project_info(p)
        projs.append({"name": label, "group": group, "path": p, "mtime": mt, "type": info["type"], "run": info["run"],
                      "env": info["env"], "git": git_info(p)})
    with LOCK:
        files = [e for e in INDEX if e[3] != "folder" and e[6] not in (DRIVE_LABEL, OFFLINE)
                 and "mac-map" not in e[2] and not e[0].endswith((".log", ".part", ".command"))
                 and not e[0].startswith(("_", ".")) and not is_pkg(e[1])]
    files.sort(key=lambda e: -e[5])
    CONT.update(at=time.time(), data={"projects": projs, "files": [entry(e) for e in files[:6]]})
    return CONT["data"]

# ---------- 4. Storage health ----------
SIZES = {"at": 0, "running": False, "items": []}
def dir_size(path):
    total = 0; newest = 0
    for r, ds, fs in os.walk(path):
        for f in fs:
            try:
                st = os.lstat(os.path.join(r, f)); total += st.st_size; newest = max(newest, st.st_mtime)
            except OSError: pass
    return total, newest
def sizes_job():
    if SIZES["running"]: return
    SIZES["running"] = True
    targets = []
    for label, root in ROOTS:
        if root == SSD or not os.path.isdir(root): continue
        try:
            for n in os.listdir(root):
                p = os.path.join(root, n)
                if n.startswith(".") or not os.path.isdir(p): continue
                if p in PROJECT_DIRS:
                    targets += [os.path.join(p, x) for x in os.listdir(p) if not x.startswith(".") and os.path.isdir(os.path.join(p, x))]
                else: targets.append(p)
        except OSError: pass
    items = []
    for p in targets:
        sz, nw = dir_size(p)
        items.append({"path": p, "name": os.path.basename(p), "parent": pretty(os.path.dirname(p)), "size": sz, "newest": nw})
    items.sort(key=lambda x: -x["size"])
    SIZES.update(at=time.time(), running=False, items=items)
    _save_json(SIZES_FILE, {"at": SIZES["at"], "items": items})
    threading.Thread(target=clutter_job, daemon=True).start()
    threading.Thread(target=dups_job, daemon=True).start()
def storage():
    def du(p):
        try:
            u = shutil.disk_usage(p); return {"total": u.total, "used": u.used, "free": u.free}
        except OSError: return None
    mac = du("/" if sys.platform == "darwin" else HOME)
    ssd = du(SSD) if os.path.isdir(SSD) else None
    year = time.time() - 365 * 86400
    big = SIZES["items"][:8]
    stale = [i for i in SIZES["items"] if i["size"] > 300_000_000 and i["newest"] and i["newest"] < year][:6]
    nudges = []
    if mac and mac["free"] < 50e9: nudges.append({"level": "warn", "text": f"Only {mac['free']/1e9:.0f} GB free on your Mac. Aim for at least 50 GB."})
    if stale: nudges.append({"level": "tip", "text": f"{len(stale)} large folder{'s' if len(stale) > 1 else ''} untouched for a year could move to an external drive."})
    if ssd is None and _drive.get("path"): nudges.append({"level": "info", "text": DRIVE_LABEL + " is unplugged. Its files stay searchable."})
    cats = {"Projects": 0, "Documents": 0, "Downloads": 0, "Photos & video": 0, "Desktop": 0}
    for i in SIZES["items"]:
        p = i["path"]
        if any(p == d or p.startswith(d + os.sep) for d in PROJECT_DIRS): cats["Projects"] += i["size"]
        elif p.startswith(os.path.join(HOME, "Documents")): cats["Documents"] += i["size"]
        elif p.startswith(os.path.join(HOME, "Downloads")): cats["Downloads"] += i["size"]
        elif p.startswith(os.path.join(HOME, "Pictures")) or p.startswith(os.path.join(HOME, "Movies")): cats["Photos & video"] += i["size"]
        elif p.startswith(os.path.join(HOME, "Desktop")): cats["Desktop"] += i["size"]
    known = sum(cats.values())
    breakdown = [{"name": k, "size": v} for k, v in cats.items() if v > 0]
    if mac and SIZES["at"]: breakdown.append({"name": "Apps, system and other", "size": max(0, mac["used"] - known)})
    return {"mac": mac, "ssd": ssd, "biggest": big, "stale": stale, "nudges": nudges, "breakdown": breakdown,
            "sizes_ready": bool(SIZES["at"]), "sizes_running": SIZES["running"]}

# ---------- 5. Duplicates ----------
DUPS = {"at": 0, "running": False, "progress": 0, "groups": [], "wasted": 0}
def file_hash(p):
    h = hashlib.blake2b(digest_size=20)
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): h.update(c)
    return h.hexdigest()
def dups_job():
    if DUPS["running"]: return
    DUPS.update(running=True, progress=0)
    try: cache = json.load(open(HASH_FILE))
    except Exception: cache = {}
    newcache = {}
    def cached_hash(e):
        key = f"{e[2]}|{e[4]}|{int(e[5])}"
        h = cache.get(key) or file_hash(e[2])
        newcache[key] = h; return h
    with LOCK: data = [e for e in INDEX if e[3] != "folder" and e[6] != OFFLINE and e[4] >= 1_000_000 and not is_pkg(e[1])]
    by = {}
    for e in data: by.setdefault(e[4], []).append(e)
    cands = [v for v in by.values() if len(v) > 1]
    groups = []; done = 0; total = sum(len(v) for v in cands) or 1
    for v in cands:
        hs = {}
        for e in v:
            try: hs.setdefault(cached_hash(e), []).append(e)
            except OSError: pass
            done += 1; DUPS["progress"] = int(done * 100 / total)
        for k, g in hs.items():
            if len(g) > 1:
                g.sort(key=lambda e: (e[6] in (DRIVE_LABEL, OFFLINE), bool(re.search(r"\(\d+\)|copy| 2\.", e[1], re.I)), e[2].count(os.sep), len(e[1])))
                groups.append({"id": k[:16], "size": g[0][4], "kind": g[0][3], "wasted": g[0][4] * (len(g) - 1),
                               "files": [entry(x) for x in g]})
    groups.sort(key=lambda x: -x["wasted"])
    DUPS.update(at=time.time(), running=False, progress=100, groups=groups, wasted=sum(x["wasted"] for x in groups))
    _save_json(HASH_FILE, newcache); save_cleanup()

# ---------- 6. Rebuildable developer clutter ----------
CLUTTER_NAMES = {"node_modules", "venv", ".venv", ".next", "__pycache__", ".turbo", ".parcel-cache"}
CLUT = {"at": 0, "running": False, "items": [], "total": 0}
def clutter_job():
    if CLUT["running"]: return
    CLUT["running"] = True
    items = []
    for base in PROJECT_DIRS:
        if not os.path.isdir(base): continue
        for r, ds, fs in os.walk(base):
            hits = [d for d in ds if d in CLUTTER_NAMES]
            for d in hits:
                p = os.path.join(r, d); sz, _ = dir_size(p)
                proj = r
                rel = os.path.relpath(proj, base)
                items.append({"path": p, "name": d, "project": rel if rel != "." else os.path.basename(base),
                              "project_path": proj, "size": sz, "edited": latest_mtime(proj, 2),
                              "rebuild": "npm install" if d in ("node_modules", ".next", ".turbo", ".parcel-cache") else
                                         ("python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt" if "venv" in d else "rebuilt automatically")})
            ds[:] = [d for d in ds if d not in CLUTTER_NAMES and d not in SKIP and not d.startswith(".") and not is_pkg(d)]
    items = [i for i in items if i["size"] > 1_000_000]
    items.sort(key=lambda x: -x["size"])
    CLUT.update(at=time.time(), running=False, items=items, total=sum(i["size"] for i in items)); save_cleanup()

def cleanup_state():
    return {"dups": {k: DUPS[k] for k in ("at", "running", "progress", "wasted")} | {"groups": DUPS["groups"], "count": len(DUPS["groups"])},
            "clutter": {k: CLUT[k] for k in ("at", "running", "total")} | {"items": CLUT["items"]}}

# ---------- Move to Trash (only for verified duplicates and rebuildable folders) ----------
def trash_ok(path, why, keep=None):
    """Returns (ok, message, kept_copy)."""
    if not allowed(path) or not os.path.exists(path): return False, "Not found or not part of Mac Map.", None
    if why in ("copy", "version"):   # chosen from a group in Search, always with a file you keep
        if not os.path.isfile(path): return False, "Only files can be cleaned from Search.", None
        if not keep or keep == path or not os.path.isfile(keep) or not allowed(keep):
            return False, "Pick the file to keep first.", None
        if why == "copy" and not same_bytes(keep, path): return False, "No longer identical to the copy you kept, so it stays.", None
        return True, "", keep
    if why == "clutter":
        if os.path.basename(path) not in CLUTTER_NAMES or not os.path.isdir(path): return False, "Only rebuildable folders can be cleaned here.", None
        return True, "", None
    if why == "duplicate":
        for g in DUPS["groups"]:
            paths = [f["path"] for f in g["files"]]
            if path in paths:
                others = [p for p in paths if p != path and os.path.exists(p)]
                if not others: return False, "That's the last copy, so it stays.", None
                keeper = next((p for p in others if same_bytes(p, path)), None)
                if not keeper: return False, "No longer identical to any other copy, so it stays.", None
                return True, "", keeper
        return False, "Not a verified duplicate.", None
    return False, "Not allowed.", None
def _trash_dir_for(path):
    if path.startswith(SSD + os.sep):
        d = os.path.join(SSD, ".Trashes", str(os.getuid()))
    else:
        d = os.path.join(HOME, ".Trash")
    os.makedirs(d, exist_ok=True); return d
def _direct_trash(path):
    d = _trash_dir_for(path); base = os.path.basename(path); t = os.path.join(d, base); i = 2
    while os.path.lexists(t):
        b, e = os.path.splitext(base); t = os.path.join(d, f"{b} {i}{e}"); i += 1
    shutil.move(path, t)
def move_to_trash(path):
    """Moves the item into the Trash folder and returns (ok, message, where_it_went) so it can be restored exactly."""
    try:
        d = _trash_dir_for(path); base = os.path.basename(path); t = os.path.join(d, base); i = 2
        while os.path.lexists(t):
            b, e = os.path.splitext(base); t = os.path.join(d, f"{b} {i}{e}"); i += 1
        shutil.move(path, t)
        return True, "ok", t
    except PermissionError:
        STATE["needs_fda"] = True
        return False, "macOS blocked this. Turn on Full Disk Access for " + RUNNER + ".", None
    except Exception as ex:
        return False, f"Couldn't move it to the Trash: {ex}", None

# ---------- 7. Trash jobs with progress + history ----------
HISTORY_FILE = os.path.join(APPDATA, "history.json")
def _ts(y, m, d, hh=12): return time.mktime((y, m, d, hh, 0, 0, 0, 0, -1))
SEED = list(CFG.get("history_seed", []))  # optional, from your private places.json
HLOCK = threading.Lock()
def load_history():
    try: return json.load(open(HISTORY_FILE))
    except Exception: return {"entries": list(SEED)}
def save_history(h):
    try:
        os.makedirs(APPDATA, exist_ok=True); json.dump(h, open(HISTORY_FILE + ".tmp", "w")); os.replace(HISTORY_FILE + ".tmp", HISTORY_FILE)
    except Exception: pass
def trash_size():
    total = 0
    for t in [os.path.join(HOME, ".Trash")] + ([os.path.join(SSD, ".Trashes", str(os.getuid()))] if os.path.isdir(SSD) else []):
        if os.path.isdir(t):
            try: total += dir_size(t)[0]
            except Exception: pass
    return total
def mac_free():
    try: return shutil.disk_usage("/" if sys.platform == "darwin" else HOME).free
    except OSError: return None
def history_view():
    with HLOCK: h = load_history()
    es = sorted(h["entries"], key=lambda e: -e["t"])
    now = time.time(); lt = time.localtime(now)
    day0 = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)); week0 = day0 - 6 * 86400
    done = [e for e in es if e.get("kind") not in ("in Trash", "restored", "note", "moved", "move undone")]
    tot = lambda lst: sum(e["bytes"] for e in lst)
    days = {}
    for e in done:
        k = time.strftime("%Y-%m-%d", time.localtime(e["t"])); days[k] = days.get(k, 0) + e["bytes"]
    view = [{k: v for k, v in e.items() if k != "moved"} | ({"count": len(e.get("moved", []))} if e.get("moved") else {}) for e in es[:100]]
    return {"entries": view, "today": tot([e for e in done if e["t"] >= day0]), "week": tot([e for e in done if e["t"] >= week0]),
            "all": tot(done), "since": min((e["t"] for e in es), default=None),
            "pending": tot([e for e in es if e.get("kind") == "in Trash"]), "days": sorted(days.items())[-30:],
            "trash": trash_size(), "mac_free": mac_free()}

JOBS = {}
GRANTS = {}
def make_grant():
    g = secrets.token_hex(16); GRANTS[g] = time.time() + 120; return g
def use_grant(g):
    exp = GRANTS.pop(g or "", 0)
    return exp > time.time()
def same_bytes(a, b):
    try:
        if os.path.getsize(a) != os.path.getsize(b): return False
        with open(a, "rb") as f, open(b, "rb") as g:
            while True:
                x = f.read(1 << 20); y = g.read(1 << 20)
                if x != y: return False
                if not x: return True
    except OSError: return False
def trash_job(jid, items):
    job = JOBS[jid]
    sizes = {g_f["path"]: g["size"] for g in DUPS["groups"] for g_f in g["files"]}
    sizes.update({i["path"]: i["size"] for i in CLUT["items"]})
    moved = []
    for it in items:
        p, why = it.get("path", ""), it.get("why", "")
        job["current"] = os.path.basename(p)
        ok, msg, keeper = trash_ok(p, why, it.get("keep"))
        where = None
        b = sizes.get(p) or (os.path.getsize(p) if os.path.isfile(p) else 0)
        if ok: ok, msg, where = move_to_trash(p)
        if ok:
            job["bytes"] += b; moved.append({"path": p, "why": why, "bytes": b, "trash": where, "kept": keeper})
        else: job["errors"].append({"path": p, "message": msg})
        job["done"] += 1
        # keep lists in sync as we go
        if ok and why == "clutter": CLUT["items"] = [i for i in CLUT["items"] if i["path"] != p]
        if ok and why != "clutter":   # any copy that left: keep Clean-up's duplicate list in step
            for g in DUPS["groups"]: g["files"] = [f for f in g["files"] if f["path"] != p]
    DUPS["groups"] = [g for g in DUPS["groups"] if len(g["files"]) > 1]
    for g in DUPS["groups"]: g["wasted"] = g["size"] * (len(g["files"]) - 1)
    DUPS["wasted"] = sum(g["wasted"] for g in DUPS["groups"]); CLUT["total"] = sum(i["size"] for i in CLUT["items"])
    if moved:
        nd = sum(1 for m in moved if m["why"] in ("duplicate", "copy")); nv = sum(1 for m in moved if m["why"] == "version"); nc = len(moved) - nd - nv
        parts = ([f"{nd} duplicate{'s' if nd > 1 else ''}"] if nd else []) + ([f"{nv} older version{'s' if nv > 1 else ''}"] if nv else []) + \
                ([f"{nc} project folder{'s' if nc > 1 else ''}"] if nc else [])
        with HLOCK:
            h = load_history()
            h["entries"].append({"id": jid, "t": time.time(), "what": "Moved " + " and ".join(parts) + " to the Trash", "bytes": job["bytes"],
                                 "kind": "in Trash", "source": "Mac Map",
                                 "moved": [{"orig": m["path"], "trash": m["trash"], "kept": m["kept"], "bytes": m["bytes"], "why": m["why"]} for m in moved]})
            save_history(h)
    job.update(finished=True, current="", trash=trash_size(), mac_free=mac_free())
    if moved: apply_changes([{"path": os.path.dirname(m["path"])} for m in moved])

def _trash_dirs():
    return [os.path.join(HOME, ".Trash")] + ([os.path.join(SSD, ".Trashes", str(os.getuid()))] if os.path.isdir(SSD) else [])
def _in_trash_dir(p):
    rp = os.path.realpath(p)
    return any(rp.startswith(os.path.realpath(t) + os.sep) for t in _trash_dirs())
def _on_drive(p): return bool(_drive.get("path")) and (p == SSD or p.startswith(SSD + os.sep))
def file_status(m, moved_kind):
    t, o = m.get("trash"), m.get("orig")
    if _on_drive(o) and not os.path.isdir(SSD): return "drive unplugged"
    if moved_kind == "moved":   # Move to…: 'trash' holds the new location
        return "in new folder" if t and os.path.lexists(t) else ("back in place" if os.path.lexists(o) else "missing")
    if t and os.path.lexists(t): return "in Trash"
    if os.path.lexists(o): return "back in place"
    return "gone"   # emptied from the Trash, or moved elsewhere
def folder_summary(paths):
    c = {}
    for p in paths: d = os.path.dirname(p); c[d] = c.get(d, 0) + 1
    return [{"path": d, "pretty": pretty(d), "count": n} for d, n in sorted(c.items(), key=lambda x: -x[1])]
def batch_view(eid):
    with HLOCK: h = load_history()
    e = next((x for x in h["entries"] if x.get("id") == eid), None)
    if not e: return {"ok": False, "message": "That clean-up isn't in History any more."}
    kind = e.get("kind"); files = []; counts = {}; bytes_by = {}
    for m in e.get("moved", []):
        st = file_status(m, "moved" if kind in ("moved", "move undone") else "trash")
        counts[st] = counts.get(st, 0) + 1; bytes_by[st] = bytes_by.get(st, 0) + (m.get("bytes") or 0)
        files.append({"orig": m.get("orig"), "orig_pretty": pretty(m.get("orig", "")), "trash": m.get("trash"), "kept": m.get("kept"),
                      "kept_pretty": pretty(m["kept"]) if m.get("kept") else None, "bytes": m.get("bytes") or 0, "status": st})
    return {"ok": True, "id": eid, "what": e.get("what"), "t": e.get("t"), "kind": kind, "bytes": e.get("bytes", 0),
            "counts": counts, "bytes_by": bytes_by, "files": files[:3000], "total": len(files),
            "folders": folder_summary([f["orig"] for f in files]), "drive": DRIVE_LABEL, "drive_on": os.path.isdir(SSD)}

def restore_entry(eid):
    with HLOCK:
        h = load_history()
        e = next((x for x in h["entries"] if x.get("id") == eid), None)
        if not e or e.get("kind") not in ("in Trash", "moved"): return {"ok": False, "message": "Nothing to restore for that clean-up."}
        was_move = e.get("kind") == "moved"
        back, missing, back_paths, why_missing, back_bytes = 0, 0, [], {}, 0
        for m in e.get("moved", []):
            t, o = m.get("trash"), m.get("orig")
            if t and os.path.lexists(t) and not os.path.lexists(o):
                try:
                    os.makedirs(os.path.dirname(o), exist_ok=True); shutil.move(t, o); back += 1; back_paths.append(o); back_bytes += m.get("bytes") or 0
                    continue
                except Exception as ex: reason = str(ex)
            elif os.path.lexists(o): reason = "already back in place"
            elif _on_drive(o) and not os.path.isdir(SSD): reason = DRIVE_LABEL + " is unplugged"
            else: reason = "no longer in the Trash"
            missing += 1; why_missing[reason] = why_missing.get(reason, 0) + 1
        if back or not e.get("moved"):
            if was_move: e["kind"] = "move undone"; e["what"] = "Undid: " + e["what"]
            else: e["kind"] = "restored"; e["what"] = e["what"].replace("Moved", "Restored", 1).replace(" to the Trash", "")
            e["restored_at"] = time.time()
        save_history(h)
    if back:
        apply_changes([{"path": d["path"]} for d in folder_summary(back_paths)])
        if not was_move:
            DUPS["at"] = 0; threading.Thread(target=dups_job, daemon=True).start()   # copies you put back show up in Clean-up again
    return {"ok": True, "restored": back, "missing": missing, "bytes": back_bytes, "folders": folder_summary(back_paths),
            "why_missing": why_missing, "was_move": was_move}

def batch_delete(eid):
    """Permanently delete just this batch's files that are still in the Trash."""
    with HLOCK:
        h = load_history()
        e = next((x for x in h["entries"] if x.get("id") == eid), None)
        if not e or e.get("kind") != "in Trash": return {"ok": False, "message": "Only a batch that's still in the Trash can be deleted for good."}
        gone, freed, skipped = 0, 0, 0
        for m in e.get("moved", []):
            t = m.get("trash")
            if t and os.path.lexists(t) and _in_trash_dir(t):
                try:
                    shutil.rmtree(t) if os.path.isdir(t) and not os.path.islink(t) else os.remove(t)
                    gone += 1; freed += m.get("bytes") or 0
                except Exception: skipped += 1
            else: skipped += 1
        e["kind"] = "deleted"; e["what"] = e["what"].replace(" to the Trash", "") .replace("Moved", "Deleted", 1) + " for good"
        save_history(h)
    return {"ok": True, "deleted": gone, "bytes": freed, "skipped": skipped, "mac_free": mac_free()}

def batch_retrash_items(eid):
    with HLOCK: h = load_history()
    e = next((x for x in h["entries"] if x.get("id") == eid), None)
    if not e or e.get("kind") != "restored": return None
    items = []
    for m in e.get("moved", []):
        o = m.get("orig")
        if not o or not os.path.lexists(o): continue
        why = m.get("why") or ("clutter" if os.path.basename(o) in CLUTTER_NAMES else ("copy" if m.get("kept") else None))
        if why == "duplicate": why = "copy" if m.get("kept") else "duplicate"
        if why: items.append({"path": o, "why": why, "keep": m.get("kept")})
    return items

def history_remove(eid):
    with HLOCK:
        h = load_history(); n = len(h["entries"])
        h["entries"] = [x for x in h["entries"] if x.get("id") != eid]
        save_history(h)
    return {"ok": len(h["entries"]) < n}

def empty_trash():
    before = mac_free(); pending_trash = trash_size()
    if sys.platform == "darwin":
        r = subprocess.run(["osascript", "-e", 'tell application "Finder" to empty trash'], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            try:
                for t in [os.path.join(HOME, ".Trash")] + ([os.path.join(SSD, ".Trashes", str(os.getuid()))] if os.path.isdir(SSD) else []):
                    if not os.path.isdir(t): continue
                    for n in os.listdir(t):
                        p = os.path.join(t, n)
                        if os.path.isdir(p) and not os.path.islink(p): shutil.rmtree(p)
                        else: os.remove(p)
            except PermissionError:
                STATE["needs_fda"] = True
                return {"ok": False, "message": "macOS blocked this. Turn on Full Disk Access for " + RUNNER + " (button at the top of Mac Map)."}
        time.sleep(2)
    after = mac_free()
    freed = max(0, (after or 0) - (before or 0)) if before and after else pending_trash
    with HLOCK:
        h = load_history()
        for e in h["entries"]:
            if e.get("kind") == "in Trash": e["kind"] = "deleted"
        h["entries"].append({"t": time.time(), "what": "Emptied the Trash", "bytes": 0, "kind": "note", "source": "Mac Map", "freed_disk": freed})
        save_history(h)
    return {"ok": True, "before": before, "after": after, "freed": freed, "trash_was": pending_trash}

# ---------- 8. Change watching (macOS FSEvents, reported by the app) ----------
_deb = {}
def debounce(name, delay, fn):
    t = _deb.get(name)
    if t: t.cancel()
    t = threading.Timer(delay, fn); t.daemon = True; _deb[name] = t; t.start()
def _entries_for(d, recursive):
    out = []
    label = next((l for l, r in ROOTS if d == r or d.startswith(r + os.sep)), None)
    if not label or not os.path.isdir(d): return out
    def add(r, names_d, names_f):
        for n in names_d:
            p = os.path.join(r, n)
            try: out.append([n.lower(), n, p, "other" if is_pkg(n) else "folder", 0, os.stat(p).st_mtime, label])
            except OSError: pass
        for n in names_f:
            if n.startswith(".") or n.endswith(".part"): continue
            p = os.path.join(r, n)
            try: st = os.lstat(p); out.append([n.lower(), n, p, kind_of(n, False), st.st_size, st.st_mtime, label])
            except OSError: pass
    try:
        if recursive:
            for r, ds, fs in os.walk(d):
                ds[:] = [x for x in ds if x not in SKIP and not x.startswith(".") and not is_pkg(x)]
                add(r, [x for x in os.listdir(r) if os.path.isdir(os.path.join(r, x)) and x not in SKIP and not x.startswith(".")], fs)
        else:
            names = os.listdir(d)
            dirs = [x for x in names if os.path.isdir(os.path.join(d, x)) and x not in SKIP and not x.startswith(".")]
            add(d, dirs, [x for x in names if os.path.isfile(os.path.join(d, x))])
    except OSError: pass
    return out
def apply_changes(changes):
    """changes: [{"path": dir, "sub": bool}] from FSEvents. Re-reads only those folders."""
    touched = 0
    for c in changes[:5000]:
        d = X(c.get("path", "")).rstrip(os.sep)
        if any(part in SKIP for part in d.split(os.sep)): continue
        if not any(d == r or d.startswith(r + os.sep) for _, r in ROOTS): continue
        rec = bool(c.get("sub"))
        with LOCK:
            if rec or not os.path.isdir(d):
                keep = [e for e in INDEX if not (e[2] == d or e[2].startswith(d + os.sep))]
            else:
                keep = [e for e in INDEX if os.path.dirname(e[2]) != d]
            known = {e[2] for e in keep}
        new = _entries_for(d, rec)
        if not rec:  # brand-new subfolders: read them fully
            for e in list(new):
                if e[3] == "folder" and e[2] not in known: new += [x for x in _entries_for(e[2], True) if x[2] != e[2]]
        if rec and os.path.isdir(d):
            try: new.append([os.path.basename(d).lower(), os.path.basename(d), d, "folder", 0, os.stat(d).st_mtime,
                             next(l for l, r in ROOTS if d == r or d.startswith(r + os.sep))])
            except Exception: pass
        with LOCK:
            INDEX[:] = keep + [e for e in new if e[2] not in known or rec]
            STATE.update(count=len(INDEX), scanned_at=time.time())
        touched += 1
    if touched:
        CONT["data"] = None
        debounce("save", 5, lambda: _save_json(INDEX_FILE, {"at": STATE["scanned_at"], "entries": list(INDEX)}))
        debounce("dups", 20, dups_job)
        debounce("sizes", 600, sizes_job)
    return touched

# ---------- 9. Search extras: copies and versions, pins, Move to ----------
_VER = [r"\s*\(\d+\)$", r"[\s_\-.]*(copy|kopie)(\s*\d+)?$", r"[\s_\-.]*v(er(sion)?)?\s*\d+(\.\d+)*$",
        r"[\s_\-.]*(final|latest|new|old|draft|edited|updated|real|backup|bak|revised|rev\s*\d*)$",
        r"[\s_\-.]*\d{4}[-_.]\d{2}[-_.]\d{2}$", r"[\s_\-]+\d{1,2}$"]
def base_name(name):
    """'Resume_v2 (1).pdf', 'resume FINAL final.pdf', 'Resume - copy.pdf' -> 'resume'"""
    stem = os.path.splitext(name.lower())[0]; s = stem
    for _ in range(5):
        before = s
        for rx in _VER: s = re.sub(rx, "", s)
        if s == before: break
    return re.sub(r"[\s_\-.]+", " ", s).strip()

HCACHE = {}
def quick_hash(p, size, mtime):
    k = f"{p}|{size}|{int(mtime)}"
    if k in HCACHE: return HCACHE[k]
    if not HCACHE.get("__loaded"):
        try: HCACHE.update(json.load(open(HASH_FILE)))
        except Exception: pass
        HCACHE["__loaded"] = True
        if k in HCACHE: return HCACHE[k]
    try: h = file_hash(p)
    except OSError: return None
    HCACHE[k] = h; return h

def search_groups(q, kind=None, root=None, days=None):
    """Groups the files in a search result: identical copies (same bytes) and versions (same name apart from v2, (1), copy, final…)."""
    res = search(q, kind, root, days, limit=200)
    files = [r for r in res if r["kind"] != "folder" and not r["offline"] and r["size"] > 0 and os.path.isfile(r["path"])]
    by_size = {}
    for r in files: by_size.setdefault(r["size"], []).append(r)
    hashes = {}; budget = 4 << 30; spent = 0
    for sz, lst in by_size.items():
        if len(lst) < 2: continue
        for r in lst:
            if spent + sz > budget: break
            h = quick_hash(r["path"], r["size"], r["mtime"]); spent += sz
            if h: hashes[r["path"]] = h
    def label(lst):
        cnt = {}
        for r in lst:
            h = hashes.get(r["path"])
            if h: cnt[h] = cnt.get(h, 0) + 1
        out = []
        for r in sorted(lst, key=lambda r: -r["mtime"]):
            h = hashes.get(r["path"]); same = cnt.get(h, 1) - 1 if h else 0
            size_twins = [x for x in lst if x is not r and x["size"] == r["size"]]
            out.append({**r, "hash": (h or "")[:12], "identical": same,
                        "same_size_different": bool(size_twins) and same == 0})
        if out: out[0]["newest"] = True
        return out
    copies = {}
    for r in files:
        h = hashes.get(r["path"])
        if h: copies.setdefault(h, []).append(r)
    vers = {}
    in_proj = lambda p: any(p.startswith(d + os.sep) for d in PROJECT_DIRS)
    for r in files:
        if in_proj(r["path"]): continue      # same-named assets in different code projects aren't versions
        b = base_name(r["name"])
        if len(b) >= 2: vers.setdefault((b, r["kind"]), []).append(r)
    groups, covered = [], set()
    for (b, k), lst in vers.items():
        contents = {hashes.get(r["path"], r["path"]) for r in lst}
        if len(lst) < 2 or len(contents) < 2: continue
        names = sorted({r["name"] for r in lst})
        groups.append({"type": "versions", "title": b, "files": label(lst), "names": len(names),
                       "folders": len({r["parent"] for r in lst}), "bytes": sum(r["size"] for r in lst)})
        covered |= {r["path"] for r in lst}
    for h, lst in copies.items():
        if len(lst) < 2 or all(r["path"] in covered for r in lst): continue
        groups.append({"type": "copies", "title": lst[0]["name"], "files": label(lst), "size": lst[0]["size"],
                       "folders": len({r["parent"] for r in lst}), "extra": lst[0]["size"] * (len(lst) - 1)})
    order = {r["path"]: i for i, r in enumerate(res)}
    groups.sort(key=lambda g: min(order.get(f["path"], 999) for f in g["files"]))
    return {"groups": groups}

PINS_FILE = os.path.join(APPDATA, "pins.json")
try: PINS = set(json.load(open(PINS_FILE)))
except Exception: PINS = set()
def set_pin(path, on):
    if on:
        if not (allowed(path) or path.startswith(SSD + os.sep)): return False
        PINS.add(path)
    else: PINS.discard(path)
    _save_json(PINS_FILE, sorted(PINS)); CONT["data"] = None; return True
def pins_view():
    with LOCK: idx = {e[2]: e for e in INDEX if e[2] in PINS}
    out = []
    for p in sorted(PINS):
        if p in idx: out.append(entry(idx[p]))
        elif os.path.exists(p):
            st = os.stat(p); out.append({"name": os.path.basename(p), "path": p, "kind": kind_of(os.path.basename(p), os.path.isdir(p)), "size": st.st_size,
                                         "mtime": st.st_mtime, "root": "", "offline": False, "parent": pretty(os.path.dirname(p)), "pinned": True})
        else:
            out.append({"name": os.path.basename(p), "path": p, "kind": kind_of(os.path.basename(p), False), "size": 0, "mtime": 0, "root": "",
                        "offline": p.startswith(SSD + os.sep), "missing": not p.startswith(SSD + os.sep), "parent": pretty(os.path.dirname(p)), "pinned": True})
    return out

def dest_ok(dest):
    """Where Move to… may put things: your home folder or the external drive, never Library or hidden folders."""
    rp = os.path.realpath(dest)
    if not os.path.isdir(rp): return False, "That folder doesn't exist."
    inside = rp.startswith(os.path.realpath(HOME) + os.sep) or (os.path.isdir(SSD) and rp.startswith(os.path.realpath(SSD) + os.sep)) or rp == os.path.realpath(SSD)
    if not inside: return False, "Pick a folder inside your home folder or on your drive."
    rel = os.path.relpath(rp, os.path.realpath(HOME)) if rp.startswith(os.path.realpath(HOME)) else ""
    if rel.split(os.sep)[0] == "Library" or any(part.startswith(".") for part in rel.split(os.sep) if part and part != "."):
        return False, "Mac Map doesn't move things into Library or hidden folders."
    return True, ""
def destinations():
    out, seen = [], set()
    for sec in CFG.get("places", []):
        for it in sec.get("items", []):
            p = X(it["path"])
            if p not in seen and os.path.isdir(p) and dest_ok(p)[0]: seen.add(p); out.append({"title": it.get("title") or os.path.basename(p), "path": p, "pretty": pretty(p)})
    for label_, r in ROOTS:
        if r not in seen and os.path.isdir(r) and dest_ok(r)[0]: seen.add(r); out.append({"title": label_, "path": r, "pretty": pretty(r)})
    return out
def move_job(jid, items, dest):
    job = JOBS[jid]; moved = []
    for p in items:
        job["current"] = os.path.basename(p)
        try:
            if not allowed(p) or not os.path.lexists(p): raise ValueError("Not found or not part of Mac Map.")
            rp, rd = os.path.realpath(p), os.path.realpath(dest)
            if os.path.dirname(rp) == rd: raise ValueError("It's already in that folder.")
            if rd == rp or rd.startswith(rp + os.sep): raise ValueError("A folder can't go inside itself.")
            base = os.path.basename(p); t = os.path.join(dest, base); i = 2
            while os.path.lexists(t):            # never overwrite: "Report 2.pdf"
                b, e = os.path.splitext(base); t = os.path.join(dest, f"{b} {i}{e}"); i += 1
            shutil.move(p, t)
            moved.append({"orig": p, "trash": t, "kept": None, "bytes": 0})
            if p in PINS: PINS.discard(p); PINS.add(t); _save_json(PINS_FILE, sorted(PINS))
        except PermissionError:
            STATE["needs_fda"] = True; job["errors"].append({"path": p, "message": "macOS blocked this. Turn on Full Disk Access for " + RUNNER + "."})
        except Exception as ex:
            job["errors"].append({"path": p, "message": str(ex)})
        job["done"] += 1
    if moved:
        n = len(moved)
        with HLOCK:
            h = load_history()
            h["entries"].append({"id": jid, "t": time.time(), "what": f"Moved {n} item{'s' if n > 1 else ''} to {pretty(dest)}", "bytes": 0,
                                 "kind": "moved", "source": "Mac Map", "moved": moved})
            save_history(h)
        apply_changes([{"path": os.path.dirname(m["orig"])} for m in moved] + [{"path": dest}])
    job.update(finished=True, current="", moved=[m["trash"] for m in moved])

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _ok_origin(self):
        host = self.headers.get("Host", "")
        return host in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "html" in ctype else ""))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if not self._ok_origin(): return self._send(403, {"error": "forbidden"})
        u = urllib.parse.urlparse(self.path); qs = urllib.parse.parse_qs(u.query)
        if u.path == "/version": return self._send(200, VERSION.encode(), "text/plain")
        if u.path == "/api/roots":
            if not APP_SECRET or self.headers.get("X-App-Secret") != APP_SECRET: return self._send(403, {"error": "forbidden"})
            return self._send(200, {"roots": [r for _, r in ROOTS if os.path.isdir(r) or r == SSD]})
        if u.path == "/api/thumb":
            if qs.get("t", [""])[0] != TOKEN: return self._send(403, {"error": "forbidden"})
            p = qs.get("path", [""])[0]
            if not allowed(p) or not os.path.isfile(p): return self._send(404, {"error": "none"})
            try:
                f, ct = thumbnail(p)
                if not f: return self._send(404, {"error": "no preview"})
                return self._send(200, open(f, "rb").read(), ct)
            except Exception: return self._send(404, {"error": "no preview"})
        if u.path in ("/", "/index.html"):
            ip = os.path.join(os.environ.get("MACMAP_WEB_DIR", HERE), "index.html")
            if not os.path.isfile(ip): ip = os.path.join(HERE, "index.html")
            if not os.path.isfile(ip): ip = os.path.join(HERE, "..", "web", "index.html")
            html = open(ip, encoding="utf-8").read().replace("__TOKEN__", TOKEN)
            return self._send(200, html.encode(), "text/html")
        if self.headers.get("X-MacMap") != TOKEN: return self._send(403, {"error": "forbidden"})
        g = lambda k, d=None: qs.get(k, [d])[0]
        if u.path == "/api/state": return self._send(200, {**STATE, "home": HOME, "ssd": os.path.isdir(SSD), "roots": [r[0] for r in ROOTS],
                                                           "drive_label": DRIVE_LABEL, "has_drive": bool(_drive.get("path")),
                                                           "project_dirs": [pretty(p) for p in PROJECT_DIRS], "config": bool(CONFIG_PATH)})
        if u.path == "/api/sections": return self._send(200, sections())
        if u.path == "/api/projects": return self._send(200, projects())
        if u.path == "/api/recent": return self._send(200, recent())
        if u.path == "/api/content": return self._send(200, content_search(g("q", "")))
        if u.path == "/api/continue": return self._send(200, continue_data())
        if u.path == "/api/storage": return self._send(200, storage())
        if u.path == "/api/cleanup": return self._send(200, cleanup_state())
        if u.path == "/api/history": return self._send(200, history_view())
        if u.path == "/api/health":
            fda = True
            try: os.listdir(os.path.join(HOME, "Desktop")); os.listdir(os.path.join(HOME, "Documents"))
            except PermissionError: fda = False
            return self._send(200, {"fda": fda and not STATE.get("denied") and not STATE.get("needs_fda"), "runner": RUNNER, "version": VERSION, "in_app": bool(APP_SECRET)})
        if u.path == "/api/job":
            j = JOBS.get(g("id", ""))
            return self._send(200 if j else 404, j or {"error": "no job"})
        if u.path == "/api/groups":
            d = g("days"); return self._send(200, search_groups(g("q", ""), g("kind"), g("root"), int(d) if d else None))
        if u.path == "/api/pins": return self._send(200, pins_view())
        if u.path == "/api/batch": return self._send(200, batch_view(g("id", "")))
        if u.path == "/api/destinations": return self._send(200, destinations())
        if u.path == "/api/search":
            d = g("days"); return self._send(200, search(g("q", ""), g("kind"), g("root"), int(d) if d else None))
        self._send(404, {"error": "not found"})
    def do_POST(self):
        if not self._ok_origin(): return self._send(403, {"error": "forbidden"})
        if self.path == "/api/authgrant":
            # Only the Mac Map app knows APP_SECRET, and it calls this only after Touch ID / your password succeeded.
            if not APP_SECRET or self.headers.get("X-App-Secret") != APP_SECRET: return self._send(403, {"ok": False})
            return self._send(200, {"ok": True, "grant": make_grant()})
        if self.path == "/api/changed":
            if not APP_SECRET or self.headers.get("X-App-Secret") != APP_SECRET: return self._send(403, {"ok": False})
            n = int(self.headers.get("Content-Length", 0) or 0)
            try: body = json.loads(self.rfile.read(n) or b"{}")
            except Exception: return self._send(400, {"ok": False})
            if body.get("full") and not STATE["scanning"]: threading.Thread(target=scan, daemon=True).start(); return self._send(200, {"ok": True, "full": True})
            return self._send(200, {"ok": True, "touched": apply_changes(body.get("changes", []))})
        if self.headers.get("X-MacMap") != TOKEN: return self._send(403, {"error": "forbidden"})
        n = int(self.headers.get("Content-Length", 0) or 0)
        try: body = json.loads(self.rfile.read(n) or b"{}")
        except Exception: return self._send(400, {"error": "bad request"})
        if self.path == "/api/open":
            ok, msg = do_action(body.get("path", ""), body.get("action", "open"))
            return self._send(200 if ok else 400, {"ok": ok, "message": msg})
        if self.path == "/api/authgrant":
            if not APP_SECRET or self.headers.get("X-App-Secret") != APP_SECRET:
                return self._send(403, {"ok": False})
            return self._send(200, {"ok": True, "grant": make_grant()})
        if self.path == "/api/restore":
            return self._send(200, restore_entry(body.get("id", "")))
        if self.path == "/api/trashjob":
            items = body.get("items", [])
            if body.get("confirm") is not True or not isinstance(items, list) or not items:
                return self._send(400, {"ok": False, "message": "Confirmation required."})
            if not use_grant(body.get("grant")):
                return self._send(401, {"ok": False, "message": "Moving files needs your Touch ID or Mac password, in the Mac Map app."})
            jid = secrets.token_hex(6)
            JOBS[jid] = {"id": jid, "total": len(items[:50000]), "done": 0, "bytes": 0, "errors": [], "current": "", "finished": False,
                         "started": time.time(), "free_before": mac_free()}
            threading.Thread(target=trash_job, args=(jid, items[:50000]), daemon=True).start()
            return self._send(200, {"ok": True, "id": jid})
        if self.path == "/api/batchdelete":
            if body.get("confirm") is not True: return self._send(400, {"ok": False, "message": "Confirmation required."})
            if not use_grant(body.get("grant")):
                return self._send(401, {"ok": False, "message": "Deleting for good needs your Touch ID or Mac password, in the Mac Map app."})
            return self._send(200, batch_delete(body.get("id", "")))
        if self.path == "/api/batchretrash":
            items = batch_retrash_items(body.get("id", ""))
            if not items: return self._send(400, {"ok": False, "message": "None of these files are back in place to move again."})
            if body.get("confirm") is not True: return self._send(400, {"ok": False, "message": "Confirmation required."})
            if not use_grant(body.get("grant")):
                return self._send(401, {"ok": False, "message": "Moving files needs your Touch ID or Mac password, in the Mac Map app."})
            jid = secrets.token_hex(6)
            JOBS[jid] = {"id": jid, "total": len(items), "done": 0, "bytes": 0, "errors": [], "current": "", "finished": False, "started": time.time(), "free_before": mac_free()}
            threading.Thread(target=trash_job, args=(jid, items), daemon=True).start()
            return self._send(200, {"ok": True, "id": jid})
        if self.path == "/api/historyremove":
            return self._send(200, history_remove(body.get("id", "")))
        if self.path == "/api/pin":
            return self._send(200, {"ok": set_pin(body.get("path", ""), bool(body.get("on")))})
        if self.path == "/api/movejob":
            items = [p for p in body.get("items", []) if isinstance(p, str)][:500]; dest = body.get("dest", "")
            if body.get("confirm") is not True or not items: return self._send(400, {"ok": False, "message": "Confirmation required."})
            ok, msg = dest_ok(dest)
            if not ok: return self._send(400, {"ok": False, "message": msg})
            if not use_grant(body.get("grant")):
                return self._send(401, {"ok": False, "message": "Moving files needs your Touch ID or Mac password, in the Mac Map app."})
            jid = secrets.token_hex(6)
            JOBS[jid] = {"id": jid, "total": len(items), "done": 0, "bytes": 0, "errors": [], "current": "", "finished": False, "started": time.time()}
            threading.Thread(target=move_job, args=(jid, items, dest), daemon=True).start()
            return self._send(200, {"ok": True, "id": jid})
        if self.path == "/api/settings":
            panes = {"fda": "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles",
                     "automation": "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation"}
            pane = panes.get(body.get("pane", "fda"))
            if sys.platform == "darwin" and pane: subprocess.run(["open", pane])
            return self._send(200, {"ok": True})
        if self.path == "/api/start":
            if STATE.pop("awaiting_start", None) and not STATE["scanning"]:
                STATE["scanning"] = True; threading.Thread(target=scan, daemon=True).start()
            return self._send(200, {"ok": True})
        if self.path == "/api/recheckperm":
            STATE["needs_fda"] = False
            if not STATE["scanning"]: threading.Thread(target=scan, daemon=True).start()
            return self._send(200, {"ok": True})
        if self.path == "/api/emptytrash":
            if body.get("confirm") is not True: return self._send(400, {"ok": False, "message": "Confirmation required."})
            if not use_grant(body.get("grant")):
                return self._send(401, {"ok": False, "message": "Emptying the Trash needs your Touch ID or Mac password, in the Mac Map app."})
            return self._send(200, empty_trash())
        if self.path == "/api/recheck":
            threading.Thread(target=dups_job, daemon=True).start(); threading.Thread(target=clutter_job, daemon=True).start()
            DUPS["at"] = 0; CLUT["at"] = 0
            return self._send(200, {"ok": True})
        if self.path == "/api/rescan":
            if not STATE["scanning"]: threading.Thread(target=scan, daemon=True).start()
            return self._send(200, {"ok": True})
        self._send(404, {"error": "not found"})

def main():
    load_cached()
    if os.environ.get("MACMAP_WAIT_START") == "1" and not STATE.get("cached"):
        STATE["awaiting_start"] = True; STATE["scanning"] = False
        print("First run: waiting for Start", flush=True)
    elif os.environ.get("MACMAP_WATCH") == "1" and STATE.get("cached") and time.time() - STATE.get("scanned_at", 0) < 7 * 86400:
        STATE["scanning"] = False      # the app replays every change since last time, so no full rescan is needed
        if not SIZES.get("at"): threading.Thread(target=sizes_job, daemon=True).start()
        elif not DUPS.get("at"): threading.Thread(target=dups_job, daemon=True).start()
    else:
        threading.Thread(target=scan, daemon=True).start()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
    print(f"Mac Map running at http://127.0.0.1:{PORT}", flush=True)
    srv.serve_forever()

if __name__ == "__main__":
    main()
