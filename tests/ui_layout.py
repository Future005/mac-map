"""Interface layout test: every view and dialog, light and dark, three window sizes, in Chromium and WebKit
(WebKit is what the Mac Map window uses). Fails on overlapping text, clipped buttons, sideways scrolling or JS errors.
Needs: pip install playwright && python3 -m playwright install webkit chromium
Run:   python3 tests/ui_layout.py [webkit|chromium ...]"""
import asyncio, json, os, sys, time, shutil, tempfile, subprocess, urllib.request
sys.path.insert(0, os.path.dirname(__file__)); import sample_mac
from playwright.async_api import async_playwright
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); PORT = 8798; U = f"http://127.0.0.1:{PORT}"
SIM = """window.MACMAP_NATIVE=true;window.webkit={messageHandlers:{macmap:{postMessage:(m)=>fetch('/api/authgrant',{method:'POST',headers:{'X-App-Secret':'test-secret','Content-Type':'application/json'},body:'{}'}).then(r=>r.json()).then(j=>window[m.cb](j.grant,null))}}};"""   # stands in for the Swift app's Touch ID bridge
CHECK = r"""
() => {
  const vis = el => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.opacity !== '0' && r.bottom > 0 && r.top < innerHeight; };
  // text-bearing leaves: elements with a direct non-empty text node
  const els = [...document.querySelectorAll('body *')].filter(e => [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) && vis(e));
  const modal = document.querySelector('.scrim');
  const scope = modal ? els.filter(e => modal.contains(e)) : els.filter(e => !e.closest('.toast'));
  const clipOf = e => { let c = {left:-1e9, top:-1e9, right:1e9, bottom:1e9};
    for (let n = e; n && n !== document.body; n = n.parentElement) { const cs = getComputedStyle(n);
      if (cs.overflowX !== 'visible' || cs.overflowY !== 'visible' || cs.textOverflow === 'ellipsis') { const r = n.getBoundingClientRect();
        c = {left:Math.max(c.left,r.left), top:Math.max(c.top,r.top), right:Math.min(c.right,r.right), bottom:Math.min(c.bottom,r.bottom)}; } }
    return c; };
  const rects = scope.map(e => { const rg = document.createRange(); rg.selectNodeContents(e); const c = clipOf(e);
     const rs=[...rg.getClientRects()].map(r=>({left:Math.max(r.left,c.left),top:Math.max(r.top,c.top),right:Math.min(r.right,c.right),bottom:Math.min(r.bottom,c.bottom)})).filter(r=>r.right-r.left>1&&r.bottom-r.top>1);
     return {e, rs}; });
  const out = [];
  for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
    const a = rects[i], b = rects[j];
    if (a.e.contains(b.e) || b.e.contains(a.e)) continue;
    for (const r1 of a.rs) for (const r2 of b.rs) {
      const w = Math.min(r1.right, r2.right) - Math.max(r1.left, r2.left), h = Math.min(r1.bottom, r2.bottom) - Math.max(r1.top, r2.top);
      if (w > 3 && h > 4) { out.push(`OVERLAP "${a.e.textContent.trim().slice(0,40)}" x "${b.e.textContent.trim().slice(0,40)}"`); break; }
    }
  }
  // buttons whose text is clipped
  document.querySelectorAll('button').forEach(b => { if (vis(b) && b.scrollWidth > b.clientWidth + 2 && getComputedStyle(b).overflow !== 'visible') out.push('CLIPPED button "' + b.textContent.trim().slice(0,30) + '"'); });
  if (document.documentElement.scrollWidth > innerWidth + 2) out.push('HORIZONTAL OVERFLOW ' + document.documentElement.scrollWidth + '>' + innerWidth);
  return [...new Set(out)];
}"""
def api(path, body=None, tok=None, hdr=None):
    h = {"Content-Type": "application/json", **({"X-MacMap": tok} if tok else {}), **(hdr or {})}
    r = urllib.request.Request(U + path, data=None if body is None else json.dumps(body).encode(), headers=h, method="GET" if body is None else "POST")
    return json.loads(urllib.request.urlopen(r).read() or b"{}")
async def scan(browser_name, p, issues):
    b = await getattr(p, browser_name).launch()
    for scheme in ("dark", "light")[:int(os.environ.get("NSCHEMES", "2"))]:
        for (w, h) in ((1440, 900), (1180, 800), (900, 900))[:int(os.environ.get("NSIZES", "3"))]:
            pg = await b.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
            errs = []; pg.on("pageerror", lambda e: errs.append("JS ERROR " + str(e)))
            await pg.add_init_script(SIM); await pg.goto(U + "/"); await pg.wait_for_timeout(3500)
            tag = f"{browser_name} {scheme} {w}px"
            async def check(name):
                for x in await pg.evaluate(CHECK) + errs: issues.setdefault(x, set()).add(f"{name} ({tag})")
                errs.clear()
            async def step(name, coro):
                try: await coro
                except Exception as e: issues.setdefault(f"STEP FAILED: {name}: " + str(e).split(chr(10))[0][:80], set()).add(tag)
            await check("overview")
            await pg.click("[data-v=search]"); await pg.fill("#q", "resume"); await pg.wait_for_timeout(2000); await check("search")
            await step("let me choose", pg.click("[data-gv=choose]", timeout=5000)); await pg.wait_for_timeout(300)
            await step("tick identical", pg.click("[data-gq=same]", timeout=5000)); await pg.wait_for_timeout(300); await check("search: group open")
            await step("trash ticked", pg.click("[data-gtrash]", timeout=5000)); await pg.wait_for_timeout(400); await check("dialog: confirm trash")
            await step("cancel", pg.click(".modal [data-r='0']", timeout=5000))
            await pg.fill("#q", "quarterly"); await pg.wait_for_timeout(2000); await check("search: long names")
            await step("hover row", pg.locator("#lists .row.click").first.hover(timeout=5000)); await pg.wait_for_timeout(300); await check("search: row actions")
            await step("move from row", pg.locator("#lists .row.click [data-ra=move]").first.click(timeout=5000)); await pg.wait_for_timeout(500); await check("dialog: move")
            await step("cancel move", pg.click(".modal [data-r='0']", timeout=5000))
            for v in ("projects", "places", "cleanup"):
                await pg.click(f"[data-v={v}]"); await pg.wait_for_timeout(1500); await check(v)
            await step("see files", pg.click("[data-open='0']", timeout=5000)); await pg.wait_for_timeout(300); await check("cleanup: see files")
            await step("open history entry", pg.locator("#cHist [data-batch]").first.click(timeout=5000)); await pg.wait_for_timeout(500); await check("dialog: history entry")
            await step("close", pg.click("#bClose", timeout=5000))
            await pg.close()
    await b.close()
async def main(browsers):
    tmp = tempfile.mkdtemp(prefix="macmap-ui-"); H, A, cfg = sample_mac.make(tmp)
    env = dict(os.environ, HOME=H, MACMAP_CONFIG=cfg, MACMAP_DATA=os.path.join(tmp, "data"), MACMAP_APP_SECRET="test-secret", MACMAP_PORT=str(PORT))
    srv = subprocess.Popen([sys.executable, os.path.join(ROOT, "engine", "server.py")], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try: urllib.request.urlopen(U + "/version"); break
            except Exception: time.sleep(0.1)
        tok = urllib.request.urlopen(U + "/").read().decode().split('const TOKEN="')[1].split('"')[0]
        time.sleep(4)
        # long History entries, the kind that wrap onto several lines
        g = lambda: api("/api/authgrant", {}, hdr={"X-App-Secret": "test-secret"})["grant"]
        long_dir = os.path.join(H, "Documents/Client work/Northwind Traders — Q4 2026 brand refresh and website relaunch/Final deliverables")
        api("/api/movejob", {"items": [os.path.join(H, "Documents/Job applications.md")], "dest": long_dir, "confirm": True, "grant": g()}, tok)
        api("/api/trashjob", {"items": [{"path": os.path.join(H, "Pictures/Holiday 2025 copy", f"IMG_{4100+i}.jpg"), "why": "copy",
                                         "keep": os.path.join(H, "Pictures/Holiday 2025", f"IMG_{4100+i}.jpg")} for i in range(1, 7)], "confirm": True, "grant": g()}, tok)
        time.sleep(2)
        issues = {}
        async with async_playwright() as p:
            for name in browsers: await scan(name, p, issues)
    finally:
        srv.terminate(); shutil.rmtree(tmp, ignore_errors=True)
    for k, v in sorted(issues.items()): print(f"FAIL {k}\n     in: {', '.join(sorted(v))[:400]}")
    print(f"{len(issues)} layout problem(s)")
    sys.exit(1 if issues else 0)
if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] or ["chromium", "webkit"]))
