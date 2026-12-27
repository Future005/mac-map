// Mac Map — native shell: its own window (no browser), Dock + menu-bar icon, runs the local engine,
// asks for Touch ID / your Mac password before anything is moved to the Trash or the Trash is emptied,
// and watches your folders with macOS FSEvents so the map stays fresh without a full rescan on every launch.
// Nothing here talks to the internet: the engine listens on 127.0.0.1 only.
import Cocoa
import WebKit
import LocalAuthentication

final class AppDelegate: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, WKUIDelegate {
    let port = 8765
    var base: URL { URL(string: "http://127.0.0.1:\(port)/")! }
    let secret = UUID().uuidString + UUID().uuidString
    var server: Process?
    var window: NSWindow!
    var web: WKWebView!
    var statusItem: NSStatusItem?
    let fm = FileManager.default
    var home: String { NSHomeDirectory() }
    var runtime: String { home + "/Library/Application Support/MacMap/runtime" }
    var userSettings: String { home + "/Library/Application Support/MacMap/places.json" }
    // The downloadable app carries a self-contained engine (no Python needed). A repo install runs server.py with python3.
    var bundledEngine: String { Bundle.main.bundlePath + "/Contents/MacOS/macmap-engine" }
    var useBundledEngine: Bool {
        let devSource = !source.isEmpty && fm.isReadableFile(atPath: source + "/engine/server.py")
        return fm.isExecutableFile(atPath: bundledEngine) && !devSource
    }
    // Where your clone of the repo lives. The installer writes it into the app bundle as source-path.txt,
    // so edits you make in the repo show up after Restart. Falls back to the copies inside the app.
    var source: String {
        let f = (Bundle.main.resourcePath ?? "") + "/source-path.txt"
        return ((try? String(contentsOfFile: f, encoding: .utf8)) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    }
    var stream: FSEventStreamRef?
    var pending: [String: Bool] = [:]
    var needFull = false
    var lastEventId: FSEventStreamEventId = 0
    var flushScheduled = false
    let defaults = UserDefaults.standard

    func applicationDidFinishLaunching(_ n: Notification) {
        buildMenus(); buildWindow()
        prepareRuntime(); startServer(); loadWhenReady(tries: 0)
        let ws = NSWorkspace.shared.notificationCenter
        ws.addObserver(self, selector: #selector(volumesChanged), name: NSWorkspace.didMountNotification, object: nil)
        ws.addObserver(self, selector: #selector(volumesChanged), name: NSWorkspace.didUnmountNotification, object: nil)
    }

    // ---------- window ----------
    func buildWindow() {
        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "macmap")
        cfg.userContentController.addUserScript(WKUserScript(source: "window.MACMAP_NATIVE = true;", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = self; web.uiDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1320, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Mac Map"
        window.minSize = NSSize(width: 900, height: 600)
        window.contentView = web; window.center(); window.setFrameAutosaveName("MacMapMain")
        window.isReleasedWhenClosed = false
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    func loadWhenReady(tries: Int) {
        var req = URLRequest(url: base.appendingPathComponent("version")); req.timeoutInterval = 1
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            DispatchQueue.main.async {
                if (resp as? HTTPURLResponse)?.statusCode == 200 { self.web.load(URLRequest(url: self.base)); self.startWatching() }
                else if tries < 40 { DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.loadWhenReady(tries: tries + 1) } }
                else { self.web.loadHTMLString("<body style='font:15px -apple-system;padding:40px;color:#888'>Mac Map couldn't start. Use the Mac Map menu → Show Log.</body>", baseURL: nil) }
            }
        }.resume()
    }
    @objc func showWindow() { window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true) }
    func applicationShouldHandleReopen(_ s: NSApplication, hasVisibleWindows f: Bool) -> Bool { showWindow(); return true }
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { false }

    // Links to other sites open in the normal browser, never inside Mac Map.
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = a.request.url, u.host != "127.0.0.1", u.scheme?.hasPrefix("http") == true { NSWorkspace.shared.open(u); decisionHandler(.cancel); return }
        decisionHandler(.allow)
    }

    // ---------- Touch ID / password ----------
    func userContentController(_ c: WKUserContentController, didReceive m: WKScriptMessage) {
        guard let body = m.body as? [String: Any] else { return }
        if body["type"] as? String == "pickFolder" { pickFolder((body["cb"] as? String) ?? "__macmapPick"); return }
        if body["type"] as? String == "relaunch" { relaunch(); return }
        guard body["type"] as? String == "auth" else { return }
        let reason = (body["reason"] as? String) ?? "approve this clean-up"
        let cb = (body["cb"] as? String) ?? "__macmapAuth"
        let ctx = LAContext()
        var err: NSError?
        guard ctx.canEvaluatePolicy(.deviceOwnerAuthentication, error: &err) else { reply(cb, nil, "Touch ID or a Mac password isn't set up"); return }
        ctx.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason) { ok, e in
            if !ok { DispatchQueue.main.async { self.reply(cb, nil, "Cancelled") }; return }
            var req = URLRequest(url: self.base.appendingPathComponent("api/authgrant"))
            req.httpMethod = "POST"; req.setValue(self.secret, forHTTPHeaderField: "X-App-Secret")
            req.setValue("application/json", forHTTPHeaderField: "Content-Type"); req.httpBody = "{}".data(using: .utf8)
            URLSession.shared.dataTask(with: req) { data, _, _ in
                var grant: String? = nil
                if let d = data, let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { grant = j["grant"] as? String }
                DispatchQueue.main.async { self.reply(cb, grant, grant == nil ? "Couldn't confirm with Mac Map" : nil) }
            }.resume()
        }
    }
    // Native folder picker for "Move to…". Returns the chosen path (or null) to the page.
    func pickFolder(_ cb: String) {
        let p = NSOpenPanel()
        p.canChooseDirectories = true; p.canChooseFiles = false; p.canCreateDirectories = true; p.allowsMultipleSelection = false
        p.prompt = "Move Here"; p.message = "Choose where to move it"
        p.directoryURL = URL(fileURLWithPath: home)
        p.beginSheetModal(for: window) { resp in
            var arg = "null"
            if resp == .OK, let url = p.url,
               let d = try? JSONSerialization.data(withJSONObject: [url.path]), let js = String(data: d, encoding: .utf8) {
                arg = String(js.dropFirst().dropLast())          // a safely quoted JS string
            }
            self.web.evaluateJavaScript("window.\(cb) && window.\(cb)(\(arg))")
        }
    }
    func reply(_ cb: String, _ grant: String?, _ error: String?) {
        let g = grant.map { "'\($0)'" } ?? "null"
        let e = error.map { "'\($0.replacingOccurrences(of: "'", with: "’"))'" } ?? "null"
        web.evaluateJavaScript("window.\(cb) && window.\(cb)(\(g), \(e))")
    }

    // ---------- engine ----------
    func prepareRuntime() {
        try? fm.createDirectory(atPath: runtime, withIntermediateDirectories: true)
        // First run of the downloaded app: give the person an editable settings file of their own.
        let def = (Bundle.main.resourcePath ?? "") + "/places.default.json"
        if !fm.fileExists(atPath: userSettings) && source.isEmpty && fm.isReadableFile(atPath: def) {
            try? fm.copyItem(atPath: def, toPath: userSettings)
        }
        let bundled = Bundle.main.resourcePath ?? ""
        let src = source
        // runtime file  <-  candidates, newest wins
        let files: [(String, [String])] = [
            ("server.py",   [src + "/engine/server.py", bundled + "/server.py"]),
            ("index.html",  [src + "/web/index.html", bundled + "/index.html"]),
            ("places.json", [src + "/config/places.json", userSettings, bundled + "/places.json", bundled + "/places.default.json", src + "/config/places.example.json", bundled + "/places.example.json"]),
        ]
        for (name, candidates) in files {
            let dst = runtime + "/" + name
            guard let pick = candidates.first(where: { fm.isReadableFile(atPath: $0) }) else { continue }
            let s = (try? fm.attributesOfItem(atPath: pick)[.modificationDate] as? Date) ?? .distantFuture
            let d = (try? fm.attributesOfItem(atPath: dst)[.modificationDate] as? Date) ?? .distantPast
            if fm.fileExists(atPath: dst) && d >= s && name != "places.json" { continue }
            let tmp = dst + ".new"; try? fm.removeItem(atPath: tmp)
            if (try? fm.copyItem(atPath: pick, toPath: tmp)) != nil { try? fm.removeItem(atPath: dst); try? fm.moveItem(atPath: tmp, toPath: dst) }
        }
    }
    func startServer() {
        for pat in ["MacMap/runtime/server.py", "Contents/MacOS/macmap-engine"] {
            let k = Process(); k.launchPath = "/usr/bin/pkill"; k.arguments = ["-f", pat]; try? k.run(); k.waitUntilExit()
        }
        let p = Process()
        if useBundledEngine { p.launchPath = bundledEngine; p.arguments = [] }
        else { p.launchPath = "/usr/bin/python3"; p.arguments = [runtime + "/server.py"] }
        var env = ProcessInfo.processInfo.environment
        env["MACMAP_WEB_DIR"] = runtime
        env["MACMAP_WAIT_START"] = "1"      // first run: wait for the person to press Start on the welcome screen
        env["MACMAP_RUNNER"] = "Mac Map"; env["MACMAP_APP_SECRET"] = secret
        env["MACMAP_CONFIG"] = runtime + "/places.json"
        // With a saved FSEvents position we can replay every change since last time, so the engine may skip the full scan.
        if defaults.object(forKey: "fsLastEventId") != nil { env["MACMAP_WATCH"] = "1" }
        p.environment = env
        let logURL = URL(fileURLWithPath: home + "/Library/Logs/macmap.log")
        fm.createFile(atPath: logURL.path, contents: nil)
        if let h = try? FileHandle(forWritingTo: logURL) { p.standardOutput = h; p.standardError = h }
        do { try p.run(); server = p } catch {
            let a = NSAlert(); a.messageText = "Mac Map couldn't start"
            a.informativeText = useBundledEngine ? "The engine inside the app couldn't run. Try downloading Mac Map again." : "Python 3 wasn't found. Install the Xcode Command Line Tools and try again."
            a.runModal()
        }
    }
    @objc func restart() { stopWatching(); server?.terminate(); server = nil; prepareRuntime()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { self.startServer(); self.loadWhenReady(tries: 0) } }
    @objc func reload() { web.reload() }
    @objc func openFDA() { NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles")!) }
    // Quit and open again, so a Full Disk Access change takes effect.
    @objc func relaunch() {
        let cfg = NSWorkspace.OpenConfiguration(); cfg.createsNewApplicationInstance = true
        stopWatching(); server?.terminate(); server = nil
        NSWorkspace.shared.openApplication(at: Bundle.main.bundleURL, configuration: cfg) { _, _ in DispatchQueue.main.async { NSApp.terminate(nil) } }
    }
    @objc func editSettings() {
        let path = source.isEmpty ? userSettings : source + "/config/places.json"
        if !fm.fileExists(atPath: path), let def = Bundle.main.path(forResource: "places.default", ofType: "json") { try? fm.copyItem(atPath: def, toPath: path) }
        let p = Process(); p.launchPath = "/usr/bin/open"; p.arguments = ["-e", path]; try? p.run()
    }
    @objc func showLog() { NSWorkspace.shared.open(URL(fileURLWithPath: home + "/Library/Logs/macmap.log")) }
    func applicationWillTerminate(_ n: Notification) { stopWatching(); server?.terminate() }

    // ---------- change watching (FSEvents) ----------
    // macOS keeps a journal of folder changes. We ask the engine which folders to watch, replay the journal from where
    // we stopped last time, and send only the changed folder paths (never file contents) to the local engine.
    func secretRequest(_ path: String, body: [String: Any]? = nil) -> URLRequest {
        var r = URLRequest(url: base.appendingPathComponent(path)); r.setValue(secret, forHTTPHeaderField: "X-App-Secret"); r.timeoutInterval = 10
        if let b = body { r.httpMethod = "POST"; r.setValue("application/json", forHTTPHeaderField: "Content-Type"); r.httpBody = try? JSONSerialization.data(withJSONObject: b) }
        return r
    }
    func startWatching() {
        guard stream == nil else { return }
        URLSession.shared.dataTask(with: secretRequest("api/roots")) { data, _, _ in
            guard let d = data, let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
                  let roots = j["roots"] as? [String] else { return }
            DispatchQueue.main.async { self.createStream(roots.filter { self.fm.fileExists(atPath: $0) }) }
        }.resume()
    }
    func createStream(_ roots: [String]) {
        guard !roots.isEmpty, stream == nil else { return }
        var ctx = FSEventStreamContext(version: 0, info: Unmanaged.passUnretained(self).toOpaque(), retain: nil, release: nil, copyDescription: nil)
        let saved = defaults.object(forKey: "fsLastEventId") as? NSNumber
        let since = saved.map { FSEventStreamEventId($0.uint64Value) } ?? FSEventStreamEventId(kFSEventStreamEventIdSinceNow)
        let cb: FSEventStreamCallback = { _, info, count, paths, flags, ids in
            let me = Unmanaged<AppDelegate>.fromOpaque(info!).takeUnretainedValue()
            let list = Unmanaged<CFArray>.fromOpaque(paths).takeUnretainedValue() as! [String]
            for i in 0..<count { me.note(list[i], flags[i], ids[i]) }
        }
        let flags = UInt32(kFSEventStreamCreateFlagUseCFTypes | kFSEventStreamCreateFlagWatchRoot)
        guard let s = FSEventStreamCreate(nil, cb, &ctx, roots as CFArray, since, 1.5, flags) else { return }
        FSEventStreamSetDispatchQueue(s, DispatchQueue.main)
        FSEventStreamStart(s); stream = s
        if saved == nil { defaults.set(NSNumber(value: FSEventsGetCurrentEventId()), forKey: "fsLastEventId") }
    }
    func note(_ path: String, _ f: FSEventStreamEventFlags, _ id: FSEventStreamEventId) {
        let flags = Int(f)
        lastEventId = max(lastEventId, id)
        if flags & kFSEventStreamEventFlagHistoryDone != 0 { scheduleFlush(); return }
        if flags & (kFSEventStreamEventFlagUserDropped | kFSEventStreamEventFlagKernelDropped | kFSEventStreamEventFlagRootChanged | kFSEventStreamEventFlagEventIdsWrapped) != 0 { needFull = true }
        let sub = flags & kFSEventStreamEventFlagMustScanSubDirs != 0
        let dir = path.hasSuffix("/") ? String(path.dropLast()) : path
        pending[dir] = (pending[dir] ?? false) || sub
        scheduleFlush()
    }
    func scheduleFlush() {
        guard !flushScheduled else { return }
        flushScheduled = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.flush() }
    }
    func flush() {
        flushScheduled = false
        let full = needFull || pending.count > 4000
        let changes = pending.map { ["path": $0.key, "sub": $0.value] as [String: Any] }
        let upTo = lastEventId
        guard full || !changes.isEmpty else { if upTo > 0 { defaults.set(NSNumber(value: upTo), forKey: "fsLastEventId") }; return }
        pending = [:]; needFull = false
        let body: [String: Any] = full ? ["full": true] : ["changes": changes]
        URLSession.shared.dataTask(with: secretRequest("api/changed", body: body)) { _, resp, _ in
            if (resp as? HTTPURLResponse)?.statusCode == 200 {
                DispatchQueue.main.async { self.defaults.set(NSNumber(value: upTo), forKey: "fsLastEventId") }
            }
        }.resume()
    }
    func stopWatching() {
        if let s = stream { FSEventStreamStop(s); FSEventStreamInvalidate(s); FSEventStreamRelease(s); stream = nil }
    }
    @objc func volumesChanged(_ n: Notification) {
        // A drive was plugged in or out: watch the new set of folders.
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { self.stopWatching(); self.startWatching() }
    }

    // ---------- menus ----------
    func buildMenus() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Restart Mac Map", action: #selector(restart), keyEquivalent: "")
        appMenu.addItem(withTitle: "Full Disk Access Settings…", action: #selector(openFDA), keyEquivalent: "")
        appMenu.addItem(withTitle: "Edit Settings…", action: #selector(editSettings), keyEquivalent: ",")
        appMenu.addItem(withTitle: "Show Log", action: #selector(showLog), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Mac Map", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Mac Map", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let editItem = NSMenuItem(); main.addItem(editItem)
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        let viewItem = NSMenuItem(); main.addItem(viewItem)
        let view = NSMenu(title: "View")
        view.addItem(withTitle: "Reload", action: #selector(reload), keyEquivalent: "r")
        viewItem.submenu = view
        let winItem = NSMenuItem(); main.addItem(winItem)
        let win = NSMenu(title: "Window")
        win.addItem(withTitle: "Show Mac Map", action: #selector(showWindow), keyEquivalent: "0")
        win.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        win.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        winItem.submenu = win
        NSApp.mainMenu = main

        let si = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        if let img = NSImage(systemSymbolName: "map", accessibilityDescription: "Mac Map") { img.isTemplate = true; si.button?.image = img }
        let m = NSMenu()
        let show = m.addItem(withTitle: "Show Mac Map", action: #selector(showWindow), keyEquivalent: ""); show.target = self
        let rs = m.addItem(withTitle: "Restart", action: #selector(restart), keyEquivalent: ""); rs.target = self
        m.addItem(.separator())
        let q = m.addItem(withTitle: "Quit Mac Map", action: #selector(NSApplication.terminate(_:)), keyEquivalent: ""); q.target = NSApp
        si.menu = m; statusItem = si
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
