"""Builds an invented sample Mac (home folder + external drive) for tests. No real data.
Usage: python3 tests/sample_mac.py /tmp/macmap-sample   -> prints the places.json path"""
import os, sys, json, time
def make(root):
    H = os.path.join(root, "home"); A = os.path.join(root, "Volumes", "Archive")
    def w(rel, data, days=1, base=H):
        p = os.path.join(base, rel); os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f: f.write(data)
        t = time.time() - days * 86400; os.utime(p, (t, t)); return p
    rnd = lambda n, seed: (bytes([seed]) * 64 + os.urandom(16)) * (n // 80)
    resume = rnd(1_600_000, 1)
    for d, days in [("Downloads", 40), ("Desktop", 22), ("Documents", 30), ("Documents/Jobs 2026", 12), ("Downloads/Old downloads", 90)]:
        w(f"{d}/Resume - final.pdf", resume, days)
    w("Downloads/Resume (1).pdf", resume, 5)
    w("Documents/Jobs 2026/Resume v3.pdf", rnd(1_700_000, 2), 3)
    w("Downloads/resume_v2.pdf", rnd(1_650_000, 3), 60)
    w("Desktop/Resume v1.pdf", rnd(1_500_000, 4), 150)
    w("Documents/Job applications.md", b"# Applications\n- Northwind: sent resume\n", 2)
    long_dir = "Documents/Client work/Northwind Traders — Q4 2026 brand refresh and website relaunch/Final deliverables"
    big = rnd(1_200_000, 5)
    w(f"{long_dir}/Quarterly business review – final presentation for the leadership offsite (v4, approved by everyone).key", big, 1)
    w("Downloads/Quarterly business review – final presentation for the leadership offsite (v4, approved by everyone).key", big, 1)
    for i in range(1, 7):
        b = rnd(1_100_000, 10 + i); w(f"Pictures/Holiday 2025/IMG_{4100+i}.jpg", b, 200); w(f"Pictures/Holiday 2025 copy/IMG_{4100+i}.jpg", b, 200)
    for n in ["Documents/Budget 2026.xlsx", "Desktop/Notes.txt", "Movies/Demo.mov"]: w(n, os.urandom(20000), 4)
    w("Desktop/projects/demo-app/README.md", b"# demo", 0.2); w("Desktop/projects/demo-app/node_modules/x/index.js", os.urandom(5000), 1)
    w("Old projects/Resume 2019.pdf", b"%PDF resume 2019", 900, base=A)
    cfg = {"search_roots": [{"label": n, "path": os.path.join(H, n)} for n in ["Desktop", "Documents", "Downloads", "Pictures", "Movies"]],
           "project_folders": [os.path.join(H, "Desktop/projects")],
           "external_drive": {"label": "Archive drive", "path": A},
           "places": [{"title": "Work", "items": [{"title": "Documents", "path": os.path.join(H, "Documents"), "description": "Plans and invoices"}]},
                      {"title": "Archive drive", "items": [{"title": "Old projects", "path": os.path.join(A, "Old projects"), "description": "Archive", "only_copy": True}]}]}
    p = os.path.join(root, "places.json"); json.dump(cfg, open(p, "w"), indent=1)
    return H, A, p
if __name__ == "__main__":
    print(make(sys.argv[1] if len(sys.argv) > 1 else "/tmp/macmap-sample")[2])
