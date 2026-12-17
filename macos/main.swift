// Grabby — native macOS shell.
// Starts the bundled Python server (server/app.py), shows its UI in a WKWebView window,
// and stops the server when the app quits.

import Cocoa
import WebKit

let port = 17865
let baseURL = URL(string: "http://127.0.0.1:\(port)/")!
let statusURL = URL(string: "http://127.0.0.1:\(port)/api/status")!

final class AppDelegate: NSObject, NSApplicationDelegate, WKUIDelegate, WKNavigationDelegate,
                         WKScriptMessageHandlerWithReply {
    var window: NSWindow!
    var webView: WKWebView!
    var server: Process?
    var startedAt = Date()

    // MARK: - Lifecycle

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenu()
        buildWindow()
        showMessage(title: "Starting Grabby…", detail: "", spinner: true)
        probeServer { [weak self] running in
            guard let self else { return }
            if !running { self.startServer() }
            self.startedAt = Date()
            self.waitForServer()
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        if let server, server.isRunning { server.terminate() }
    }

    // MARK: - Server

    func findPython() -> String? {
        ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
            .first { FileManager.default.isExecutableFile(atPath: $0) }
    }

    func startServer() {
        guard let script = Bundle.main.resourceURL?.appendingPathComponent("server/app.py"),
              FileManager.default.fileExists(atPath: script.path) else {
            fail("Grabby is damaged", "server/app.py is missing from the app bundle. Rebuild it with ./build.sh.")
            return
        }
        guard let python = findPython() else {
            fail("Python 3 is required", "Install it with: xcode-select --install   (or: brew install python)")
            return
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: python)
        p.arguments = [script.path, "--no-browser", "--parent-pid", String(ProcessInfo.processInfo.processIdentifier)]
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        p.environment = env
        let logDir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs")
        try? FileManager.default.createDirectory(at: logDir, withIntermediateDirectories: true)
        let logURL = logDir.appendingPathComponent("Grabby.log")
        FileManager.default.createFile(atPath: logURL.path, contents: nil)
        if let log = try? FileHandle(forWritingTo: logURL) {
            p.standardOutput = log
            p.standardError = log
        }
        do {
            try p.run()
            server = p
        } catch {
            fail("Couldn’t start Grabby", error.localizedDescription)
        }
    }

    func probeServer(_ done: @escaping (Bool) -> Void) {
        var req = URLRequest(url: statusURL)
        req.timeoutInterval = 1.5
        URLSession.shared.dataTask(with: req) { data, _, _ in
            let ok = data.map { String(decoding: $0, as: UTF8.self).contains("ytdlp") } ?? false
            DispatchQueue.main.async { done(ok) }
        }.resume()
    }

    func waitForServer() {
        probeServer { [weak self] ok in
            guard let self else { return }
            if ok {
                self.webView.load(URLRequest(url: baseURL))
            } else if let s = self.server, !s.isRunning {
                self.fail("Grabby stopped unexpectedly",
                          "Port \(port) may be in use by another app. Details: ~/Library/Logs/Grabby.log")
            } else if Date().timeIntervalSince(self.startedAt) > 20 {
                self.fail("Grabby is taking too long to start", "Details: ~/Library/Logs/Grabby.log")
            } else {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { self.waitForServer() }
            }
        }
    }

    // MARK: - Window

    func buildWindow() {
        let config = WKWebViewConfiguration()
        let ucc = config.userContentController
        ucc.addScriptMessageHandler(self, contentWorld: .page, name: "grabby")
        ucc.addUserScript(WKUserScript(
            source: "document.documentElement.classList.add('native');",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))

        webView = WKWebView(frame: .zero, configuration: config)
        webView.uiDelegate = self
        webView.navigationDelegate = self
        webView.setValue(false, forKey: "drawsBackground")
        webView.allowsMagnification = false

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 820, height: 860),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Grabby"
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(name: nil) { appearance in
            appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
                ? NSColor(srgbRed: 0x0e / 255, green: 0x0f / 255, blue: 0x12 / 255, alpha: 1)
                : NSColor(srgbRed: 0xf6 / 255, green: 0xf7 / 255, blue: 0xf9 / 255, alpha: 1)
        }
        window.minSize = NSSize(width: 560, height: 520)
        window.contentView = webView
        window.center()
        window.setFrameAutosaveName("GrabbyMainWindow")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func showMessage(title: String, detail: String, spinner: Bool) {
        let esc: (String) -> String = {
            $0.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
        }
        let html = """
        <!doctype html><meta charset="utf-8"><style>
        :root{color-scheme:light dark}
        body{margin:0;height:100vh;display:grid;place-items:center;background:transparent;
             font:14px -apple-system,BlinkMacSystemFont,sans-serif;color:#5d6370;text-align:center}
        b{display:block;color:CanvasText;font-size:15px;margin:14px 0 6px}
        code{font:12px ui-monospace,Menlo,monospace;user-select:text}
        .s{width:22px;height:22px;margin:auto;border:2.5px solid #5b6cff33;border-top-color:#5b6cff;
           border-radius:50%;animation:r .8s linear infinite}@keyframes r{to{transform:rotate(360deg)}}
        </style><div>\(spinner ? "<div class='s'></div>" : "")<b>\(esc(title))</b><code>\(esc(detail))</code></div>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    func fail(_ title: String, _ detail: String) {
        showMessage(title: title, detail: detail, spinner: false)
    }

    // MARK: - Menu

    func buildMenu() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Grabby",
                        action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Grabby", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        let hideOthers = appMenu.addItem(withTitle: "Hide Others",
                                         action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h")
        hideOthers.keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Quit Grabby", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)

        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = edit
        main.addItem(editItem)

        let viewItem = NSMenuItem()
        let view = NSMenu(title: "View")
        view.addItem(withTitle: "Reload", action: #selector(reload), keyEquivalent: "r").target = self
        view.addItem(withTitle: "Open Download Folder", action: #selector(openFolder), keyEquivalent: "o").target = self
        viewItem.submenu = view
        main.addItem(viewItem)

        let winItem = NSMenuItem()
        let win = NSMenu(title: "Window")
        win.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        win.addItem(withTitle: "Zoom", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        win.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        winItem.submenu = win
        main.addItem(winItem)
        NSApp.windowsMenu = win

        NSApp.mainMenu = main
    }

    @objc func reload() {
        probeServer { [weak self] ok in
            guard let self else { return }
            if ok { self.webView.load(URLRequest(url: baseURL)) }
            else { self.startServer(); self.startedAt = Date(); self.waitForServer() }
        }
    }

    @objc func openFolder() {
        var req = URLRequest(url: baseURL.appendingPathComponent("api/open"))
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = Data("{}".utf8)
        URLSession.shared.dataTask(with: req).resume()
    }

    // MARK: - JS bridge: window.webkit.messageHandlers.grabby.postMessage({action})

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard let body = message.body as? [String: Any], let action = body["action"] as? String else {
            replyHandler(nil, "Invalid message"); return
        }
        switch action {
        case "paste":
            replyHandler(NSPasteboard.general.string(forType: .string) ?? "", nil)
        case "pickFolder":
            let panel = NSOpenPanel()
            panel.canChooseDirectories = true
            panel.canChooseFiles = false
            panel.canCreateDirectories = true
            panel.allowsMultipleSelection = false
            panel.prompt = "Choose"
            panel.message = "Choose where to save your downloads"
            if let start = body["start"] as? String, !start.isEmpty {
                panel.directoryURL = URL(fileURLWithPath: start, isDirectory: true)
            }
            panel.beginSheetModal(for: window) { response in
                replyHandler(response == .OK ? panel.url?.path : nil, nil)
            }
        default:
            replyHandler(nil, "Unknown action")
        }
    }

    // MARK: - WebView delegates

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        // Keep the app on the local UI; open anything else in the default browser.
        if let url = action.request.url, let host = url.host, host != "127.0.0.1", url.scheme?.hasPrefix("http") == true {
            NSWorkspace.shared.open(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.beginSheetModal(for: window) { _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { reload() }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
