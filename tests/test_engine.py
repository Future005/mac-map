"""Engine tests: safety rules, copies/versions, restore, move, history. Standard library only.
Run:  python3 -m unittest discover -s tests -v"""
import os, sys, json, time, shutil, tempfile, unittest, subprocess, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(__file__)); import sample_mac
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = int(os.environ.get("MACMAP_TEST_PORT", "8799")); U = f"http://127.0.0.1:{PORT}"; SECRET = "test-secret"

class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="macmap-test-"); cls.H, cls.A, cfg = sample_mac.make(cls.tmp)
        env = dict(os.environ, HOME=cls.H, MACMAP_CONFIG=cfg, MACMAP_DATA=os.path.join(cls.tmp, "data"), MACMAP_APP_SECRET=SECRET, MACMAP_PORT=str(PORT))
        cls.p = subprocess.Popen([sys.executable, os.path.join(ROOT, "engine", "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try: urllib.request.urlopen(U + "/version"); break
            except Exception: time.sleep(0.1)
        cls.tok = urllib.request.urlopen(U + "/").read().decode().split('const TOKEN="')[1].split('"')[0]
        for _ in range(200):   # wait for the scan and the duplicate check
            st = cls.get("/api/cleanup")[1]
            if st["dups"]["at"] and not st["dups"]["running"] and not cls.get("/api/state")[1]["scanning"]: break
            time.sleep(0.2)
    @classmethod
    def tearDownClass(cls):
        cls.p.terminate(); cls.p.wait(5); shutil.rmtree(cls.tmp, ignore_errors=True)
    @classmethod
    def req(cls, path, body=None, headers=None, token=True):
        h = {"Content-Type": "application/json"}
        if token: h["X-MacMap"] = cls.tok
        h.update(headers or {})
        r = urllib.request.Request(U + path, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
        try:
            with urllib.request.urlopen(r) as resp: return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
    @classmethod
    def get(cls, path): return cls.req(path)
    def grant(self): return self.req("/api/authgrant", {}, {"X-App-Secret": SECRET})[1]["grant"]
    def wait(self, jid):
        for _ in range(300):
            d = self.get("/api/job?id=" + jid)[1]
            if d.get("finished"): return d
            time.sleep(0.1)
        self.fail("job did not finish")
    def P(self, rel): return os.path.join(self.H, rel)

    # --- access control
    def test_01_token_required(self):
        self.assertEqual(self.req("/api/search?q=x", token=False)[0], 403)
        self.assertEqual(self.req("/api/pins", token=False)[0], 403)
    def test_02_destructive_calls_need_a_grant(self):
        f = self.P("Desktop/Notes.txt")
        self.assertEqual(self.req("/api/trashjob", {"items": [{"path": f, "why": "copy", "keep": f}], "confirm": True})[0], 401)
        self.assertEqual(self.req("/api/movejob", {"items": [f], "dest": self.P("Documents"), "confirm": True})[0], 401)
        self.assertEqual(self.req("/api/emptytrash", {"confirm": True})[0], 401)
        self.assertEqual(self.req("/api/authgrant", {}, {"X-App-Secret": "wrong"})[0], 403)
    def test_03_grant_is_single_use(self):
        g = self.grant(); f = self.P("Desktop/Notes.txt")
        s, d = self.req("/api/movejob", {"items": [f], "dest": self.P("Documents"), "confirm": True, "grant": g}); self.wait(d["id"])
        self.assertEqual(self.req("/api/movejob", {"items": [self.P("Documents/Notes.txt")], "dest": self.P("Desktop"), "confirm": True, "grant": g})[0], 401)
        self.req("/api/restore", {"id": d["id"]}); self.assertTrue(os.path.exists(f))

    # --- copies and versions
    def test_10_groups_copies_and_versions(self):
        gs = self.get("/api/groups?q=resume")[1]["groups"]
        v = [g for g in gs if g["type"] == "versions"]; self.assertEqual(len(v), 1)
        files = v[0]["files"]; names = {f["name"] for f in files}
        self.assertTrue({"Resume v1.pdf", "resume_v2.pdf", "Resume v3.pdf", "Resume (1).pdf"} <= names)
        identical = [f for f in files if f["identical"] > 0]; self.assertEqual(len(identical), 6)   # 5 finals + "(1)"
        q = self.get("/api/groups?q=quarterly")[1]["groups"]; self.assertEqual(q[0]["type"], "copies"); self.assertEqual(len(q[0]["files"]), 2)
    def test_11_project_assets_are_not_versions(self):
        gs = self.get("/api/groups?q=index")[1]["groups"]; self.assertEqual(gs, [])

    # --- trash safety
    def test_20_tampered_copy_and_last_copy_stay(self):
        keep = self.P("Documents/Jobs 2026/Resume - final.pdf"); a = self.P("Downloads/Resume - final.pdf"); b = self.P("Desktop/Resume - final.pdf")
        with open(b, "r+b") as f: f.seek(100); x = f.read(1); f.seek(100); f.write(bytes([x[0] ^ 1]))
        try:
            s, d = self.req("/api/trashjob", {"items": [{"path": a, "why": "copy", "keep": keep}, {"path": b, "why": "copy", "keep": keep},
                                                       {"path": keep, "why": "copy", "keep": keep}], "confirm": True, "grant": self.grant()})
            j = self.wait(d["id"])
            self.assertFalse(os.path.exists(a)); self.assertTrue(os.path.exists(b)); self.assertTrue(os.path.exists(keep))
            self.assertEqual(len(j["errors"]), 2)
            bv = self.get("/api/batch?id=" + d["id"])[1]; self.assertEqual(bv["counts"], {"in Trash": 1})
            r = self.req("/api/restore", {"id": d["id"]})[1]
            self.assertEqual(r["restored"], 1); self.assertEqual(r["folders"][0]["pretty"], "~/Downloads"); self.assertTrue(os.path.exists(a))
            self.assertFalse(self.req("/api/restore", {"id": d["id"]})[1]["ok"])         # can't restore twice
            self.assertEqual(self.get("/api/batch?id=" + d["id"])[1]["counts"], {"back in place": 1})
        finally:
            with open(b, "r+b") as f: f.seek(100); x = f.read(1); f.seek(100); f.write(bytes([x[0] ^ 1]))
    def test_21_version_needs_a_keeper(self):
        v = self.P("Desktop/Resume v1.pdf")
        s, d = self.req("/api/trashjob", {"items": [{"path": v, "why": "version"}], "confirm": True, "grant": self.grant()})
        j = self.wait(d["id"]); self.assertTrue(os.path.exists(v)); self.assertEqual(len(j["errors"]), 1)
    def test_22_retrash_then_delete_for_good(self):
        keep = self.P("Documents/Jobs 2026/Resume - final.pdf"); a = self.P("Downloads/Old downloads/Resume - final.pdf")
        s, d = self.req("/api/trashjob", {"items": [{"path": a, "why": "copy", "keep": keep}], "confirm": True, "grant": self.grant()}); self.wait(d["id"])
        self.req("/api/restore", {"id": d["id"]}); self.assertTrue(os.path.exists(a))
        self.assertEqual(self.req("/api/batchretrash", {"id": d["id"], "confirm": True})[0], 401)
        s, d2 = self.req("/api/batchretrash", {"id": d["id"], "confirm": True, "grant": self.grant()}); self.wait(d2["id"])
        self.assertFalse(os.path.exists(a))
        self.assertEqual(self.req("/api/batchdelete", {"id": d2["id"], "confirm": True})[0], 401)
        r = self.req("/api/batchdelete", {"id": d2["id"], "confirm": True, "grant": self.grant()})[1]; self.assertEqual(r["deleted"], 1)
        self.assertEqual(self.get("/api/batch?id=" + d2["id"])[1]["counts"], {"gone": 1})
        self.assertTrue(self.req("/api/historyremove", {"id": d2["id"]})[1]["ok"]); self.assertFalse(self.get("/api/batch?id=" + d2["id"])[1]["ok"])
        shutil.copy(keep, a)

    # --- move
    def test_30_move_rules(self):
        f = self.P("Documents/Budget 2026.xlsx"); dest = self.P("Desktop")
        os.makedirs(self.P("Library"), exist_ok=True)
        self.assertEqual(self.req("/api/movejob", {"items": [f], "dest": self.P("Library"), "confirm": True, "grant": self.grant()})[0], 400)
        self.assertEqual(self.req("/api/movejob", {"items": [f], "dest": "/etc", "confirm": True, "grant": self.grant()})[0], 400)
        open(os.path.join(dest, "Budget 2026.xlsx"), "wb").write(b"other")
        s, d = self.req("/api/movejob", {"items": [f], "dest": dest, "confirm": True, "grant": self.grant()}); j = self.wait(d["id"])
        self.assertEqual(os.path.basename(j["moved"][0]), "Budget 2026 2.xlsx")               # never overwrites
        self.assertEqual(open(os.path.join(dest, "Budget 2026.xlsx"), "rb").read(), b"other")
        self.req("/api/restore", {"id": d["id"]}); self.assertTrue(os.path.exists(f)); os.remove(os.path.join(dest, "Budget 2026.xlsx"))

    # --- pins
    def test_40_pins(self):
        f = self.P("Desktop/Resume v1.pdf")
        self.assertTrue(self.req("/api/pin", {"path": f, "on": True})[1]["ok"])
        self.assertEqual(self.get("/api/search?q=resume")[1][0]["path"], f)
        self.assertFalse(self.req("/api/pin", {"path": "/etc/passwd", "on": True})[1]["ok"])
        self.req("/api/pin", {"path": f, "on": False})

    # --- name normalisation
    def test_50_base_name(self):
        src = open(os.path.join(ROOT, "engine", "server.py")).read()
        ns = {"os": os, "re": __import__("re")}; exec(src[src.index("_VER = ["):src.index("HCACHE = {}")], ns)
        for n, want in [("Resume_v2 (1).pdf", "resume"), ("resume FINAL final.pdf", "resume"), ("Resume copy.pdf", "resume"),
                        ("Report v3.1.key", "report"), ("Resume 2024.pages", "resume 2024"), ("IMG_2231.HEIC", "img 2231")]:
            self.assertEqual(ns["base_name"](n), want, n)

if __name__ == "__main__": unittest.main(verbosity=2)
