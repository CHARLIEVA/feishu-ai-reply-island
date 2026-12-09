import AppKit
import Carbon
import CoreGraphics
import Foundation
import OSLog
import QuartzCore
import WebKit

private let islandLogger = Logger(subsystem: "com.local.feishu-knowledge-island", category: "interaction")

private let kHotkeySignature: OSType = 0x464B4131 // 'FKA1'
private let kHotkeyClipboardID: UInt32 = 1 // Option+Shift+K
private let kHotkeyQuickAskID: UInt32 = 2  // Option+Shift+J

enum ScreenPreference: String {
    case followFeishu = "follow_feishu"
    case notchScreen = "notch"
    case externalScreen = "external"
}

final class DynamicIslandPanel: NSPanel {
    var allowKeyFocus: Bool = false

    override var canBecomeKey: Bool { allowKeyFocus }
    override var canBecomeMain: Bool { false }
}

final class AppDelegate: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    private var statusItem: NSStatusItem!
    private var panel: DynamicIslandPanel!
    private var webView: WKWebView!
    private var consoleWindow: NSWindow?
    private var viewportWidth: NSLayoutConstraint!
    private var viewportHeight: NSLayoutConstraint!
    private var serverProcess: Process?
    private var ownsServer = false
    private var hotKeyRefs: [EventHotKeyRef?] = []
    private let serverPort = ProcessInfo.processInfo.environment["FKA_SERVER_PORT"].flatMap(Int.init)
        .flatMap { (1024...65535).contains($0) ? $0 : nil } ?? 18765
    private var packagedBackend: URL? {
        guard ProcessInfo.processInfo.environment["FKA_PROJECT_DIR"] == nil,
              let resourceURL = Bundle.main.resourceURL else { return nil }
        let backend = resourceURL.appendingPathComponent("backend/FeishuKnowledgeBackend")
        return FileManager.default.isExecutableFile(atPath: backend.path) ? backend : nil
    }
    private var projectDir: String = ""

    private var currentMode: String = "idle"
    private var currentWidth: CGFloat = 355
    private var currentHeight: CGFloat = 32
    private var screenPref: ScreenPreference = .followFeishu
    private var outsideClickMonitor: Any?
    private var pointerTimer: Timer?
    private var lastPointerInPanel: NSPoint?

    private var pollMenuItem: NSMenuItem!
    private var openaiMenuItem: NSMenuItem!
    private var codexMenuItem: NSMenuItem!
    private var screenFollowItem: NSMenuItem!
    private var screenNotchItem: NSMenuItem!
    private var screenExternalItem: NSMenuItem!

    static weak var shared: AppDelegate?

    func applicationDidFinishLaunching(_ notification: Notification) {
        AppDelegate.shared = self
        NSApp.setActivationPolicy(.accessory)

        resolveProjectDir()
        ensureBackendRunning()
        setupMenuBar()
        setupPanel()
        registerGlobalHotkeys()
        observeScreenAndFocus()
        loadOverlayWhenReady(openConsole: packagedBackend != nil && !CommandLine.arguments.contains("--background"))
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        menuOpenConsole()
        return false
    }

    func applicationWillTerminate(_ notification: Notification) {
        pointerTimer?.invalidate()
        if let mon = outsideClickMonitor {
            NSEvent.removeMonitor(mon)
        }
        for ref in hotKeyRefs {
            if let r = ref {
                UnregisterEventHotKey(r)
            }
        }
        if ownsServer, let proc = serverProcess, proc.isRunning {
            proc.terminate()
        }
    }

    private func resolveProjectDir() {
        if let envDir = ProcessInfo.processInfo.environment["FKA_PROJECT_DIR"], !envDir.isEmpty {
            projectDir = envDir
            return
        }
        let bundleURL = Bundle.main.bundleURL
        let candidate = bundleURL.deletingLastPathComponent().path
        if FileManager.default.fileExists(atPath: (candidate as NSString).appendingPathComponent("server.py")) {
            projectDir = candidate
            return
        }
        projectDir = FileManager.default.currentDirectoryPath
    }

    private func isBackendUp() -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(serverPort)/api/health") else { return false }
        var req = URLRequest(url: url)
        req.timeoutInterval = 0.8
        let sem = DispatchSemaphore(value: 0)
        var ok = false
        URLSession.shared.dataTask(with: req) { _, resp, _ in
            if let http = resp as? HTTPURLResponse, http.statusCode == 200 {
                ok = true
            }
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 1.0)
        return ok
    }

    private func ensureBackendRunning() {
        if isBackendUp() {
            ownsServer = false
            return
        }
        let proc = Process()
        if let backend = packagedBackend {
            proc.executableURL = backend
            proc.arguments = ["--port", "\(serverPort)"]
            proc.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
        } else {
            let serverScript = (projectDir as NSString).appendingPathComponent("server.py")
            guard FileManager.default.fileExists(atPath: serverScript) else { return }
            let pythonCandidates = [
                "/opt/homebrew/bin/python3",
                "/usr/local/bin/python3",
                "/usr/bin/python3",
            ]
            let pythonPath = pythonCandidates.first { FileManager.default.isExecutableFile(atPath: $0) } ?? "/usr/bin/python3"
            proc.executableURL = URL(fileURLWithPath: pythonPath)
            proc.arguments = [serverScript, "--port", "\(serverPort)"]
            proc.currentDirectoryURL = URL(fileURLWithPath: projectDir)
        }
        var env = ProcessInfo.processInfo.environment
        let extraPath = "\(NSHomeDirectory())/.local/bin:/opt/homebrew/bin:/usr/local/bin"
        env["PATH"] = "\(extraPath):\(env["PATH"] ?? "/usr/bin:/bin")"
        proc.environment = env
        proc.standardOutput = FileHandle.nullDevice
        proc.standardError = FileHandle.nullDevice

        do {
            try proc.run()
            serverProcess = proc
            ownsServer = true
        } catch {
            NSLog("Failed to launch backend server: \(error)")
        }
    }

    private func setupMenuBar() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.title = "✦"
            button.toolTip = "飞书相关知识灵动岛（⌥⇧K 查剪贴板 · ⌥⇧J 展开/收起）"
        }

        let menu = NSMenu()

        let toggleItem = NSMenuItem(title: "展开 / 收起灵动岛 (⌥⇧J)", action: #selector(menuToggleIsland), keyEquivalent: "")
        toggleItem.target = self
        menu.addItem(toggleItem)

        let clipItem = NSMenuItem(title: "立即查询剪贴板 (⌥⇧K)", action: #selector(menuQueryClipboard), keyEquivalent: "")
        clipItem.target = self
        menu.addItem(clipItem)

        let latestItem = NSMenuItem(title: "弹出最近一条相关知识", action: #selector(menuShowLatest), keyEquivalent: "")
        latestItem.target = self
        menu.addItem(latestItem)

        menu.addItem(.separator())

        pollMenuItem = NSMenuItem(title: "自动监听飞书新消息", action: #selector(menuTogglePoll), keyEquivalent: "")
        pollMenuItem.target = self
        pollMenuItem.state = .on
        menu.addItem(pollMenuItem)

        menu.addItem(.separator())

        openaiMenuItem = NSMenuItem(title: "模型引擎：OpenAI API", action: #selector(menuUseOpenAI), keyEquivalent: "")
        openaiMenuItem.target = self
        openaiMenuItem.state = .on
        menu.addItem(openaiMenuItem)

        codexMenuItem = NSMenuItem(title: "模型引擎：本地 Codex CLI", action: #selector(menuUseCodex), keyEquivalent: "")
        codexMenuItem.target = self
        codexMenuItem.state = .off
        menu.addItem(codexMenuItem)

        menu.addItem(.separator())

        screenFollowItem = NSMenuItem(title: "灵动岛屏幕：跟随飞书所在屏", action: #selector(menuScreenFollow), keyEquivalent: "")
        screenFollowItem.target = self
        screenFollowItem.state = .on
        menu.addItem(screenFollowItem)

        screenNotchItem = NSMenuItem(title: "灵动岛屏幕：固定在 MacBook 刘海屏", action: #selector(menuScreenNotch), keyEquivalent: "")
        screenNotchItem.target = self
        menu.addItem(screenNotchItem)

        screenExternalItem = NSMenuItem(title: "灵动岛屏幕：固定在外接显示器", action: #selector(menuScreenExternal), keyEquivalent: "")
        screenExternalItem.target = self
        menu.addItem(screenExternalItem)

        menu.addItem(.separator())

        let consoleItem = NSMenuItem(title: "打开灵动岛控制台…", action: #selector(menuOpenConsole), keyEquivalent: "")
        consoleItem.target = self
        menu.insertItem(consoleItem, at: 0)
        menu.insertItem(.separator(), at: 1)

        let quitItem = NSMenuItem(title: "退出相关知识灵动岛", action: #selector(menuQuit), keyEquivalent: "q")
        quitItem.target = self
        menu.addItem(quitItem)

        statusItem.menu = menu
    }

    private func setupPanel() {
        let initialRect = NSRect(x: 0, y: 0, width: currentWidth, height: currentHeight)
        panel = DynamicIslandPanel(
            contentRect: initialRect,
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        // Sit right over the menu bar / notch area cleanly
        panel.level = NSWindow.Level(rawValue: Int(CGWindowLevelForKey(.mainMenuWindow)) + 3)
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = false
        panel.animationBehavior = .none
        panel.hidesOnDeactivate = false
        panel.isMovableByWindowBackground = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]

        let cfg = WKWebViewConfiguration()
        cfg.userContentController.add(self, name: "native")

        webView = WKWebView(frame: .zero, configuration: cfg)
        webView.translatesAutoresizingMaskIntoConstraints = false
        webView.setValue(false, forKey: "drawsBackground")
        if #available(macOS 12.0, *) {
            webView.underPageBackgroundColor = .clear
        }
        webView.wantsLayer = true
        webView.layer?.backgroundColor = NSColor.clear.cgColor
        webView.navigationDelegate = self

        // The panel clips a stable WebKit viewport while the pill animates inside it.
        let contentView = NSView(frame: initialRect)
        contentView.wantsLayer = true
        contentView.clipsToBounds = true
        panel.contentView = contentView
        contentView.addSubview(webView)
        viewportWidth = webView.widthAnchor.constraint(equalToConstant: 640)
        viewportHeight = webView.heightAnchor.constraint(equalToConstant: 640)
        NSLayoutConstraint.activate([
            viewportWidth,
            viewportHeight,
            webView.centerXAnchor.constraint(equalTo: contentView.centerXAnchor),
            webView.topAnchor.constraint(equalTo: contentView.topAnchor),
        ])

        positionTopCenter(width: currentWidth, height: currentHeight)
        panel.orderFrontRegardless()
    }

    private func observeScreenAndFocus() {
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(screenConfigChanged),
            name: NSApplication.didChangeScreenParametersNotification,
            object: nil
        )

        // Collapse expanded island smoothly if the user clicks outside in another app
        outsideClickMonitor = NSEvent.addGlobalMonitorForEvents(matching: [.leftMouseDown, .rightMouseDown]) { [weak self] _ in
            guard let self = self else { return }
            if self.currentMode == "expanded" || self.currentMode == "peek" {
                let mouseLoc = NSEvent.mouseLocation
                if !self.panel.frame.contains(mouseLoc) {
                    DispatchQueue.main.async {
                        self.evalJS("window.__fka && window.__fka.collapseIsland();")
                    }
                }
            }
        }
    }

    @objc private func screenConfigChanged() {
        positionTopCenter(width: currentWidth, height: currentHeight)
    }

    private func loadOverlayWhenReady(openConsole: Bool) {
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            while !self.isBackendUp() {
                Thread.sleep(forTimeInterval: 0.5)
            }
            DispatchQueue.main.async {
                if let url = URL(string: "http://127.0.0.1:\(self.serverPort)/overlay") {
                    self.webView.load(URLRequest(url: url))
                    if openConsole || self.consoleWindow?.isVisible == true {
                        self.menuOpenConsole()
                    }
                }
            }
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        let screen = targetScreen()
        let notch = notchDimensions(screen)
        evalJS("window.__fka && window.__fka.setNotch(\(notch.width), \(notch.height));")
        positionTopCenter(width: currentWidth, height: currentHeight)
        panel.orderFrontRegardless()
        lastPointerInPanel = nil
        if pointerTimer == nil {
            // A nonactivating panel can miss WebKit pointer events while another app has focus.
            let timer = Timer(timeInterval: 0.08, repeats: true) { [weak self] _ in
                self?.updateOverlayPointer()
            }
            timer.tolerance = 0.01
            RunLoop.main.add(timer, forMode: .common)
            pointerTimer = timer
        }
    }

    private func updateOverlayPointer() {
        let cursor = NSEvent.mouseLocation
        var point = NSPoint(x: -1, y: -1)
        if panel.isVisible && panel.frame.contains(cursor) {
            let location = webView.convert(panel.convertPoint(fromScreen: cursor), from: nil)
            let y = webView.isFlipped ? location.y : webView.bounds.maxY - location.y
            point = NSPoint(x: location.x, y: y)
        }
        guard lastPointerInPanel != point else { return }
        lastPointerInPanel = point
        evalJS("window.__fka?.updatePointer(\(point.x), \(point.y));")
    }

    private func notchDimensions(_ screen: NSScreen) -> (width: CGFloat, height: CGFloat) {
        if #available(macOS 12.0, *) {
            let h = screen.safeAreaInsets.top
            if h > 0,
               let left = screen.auxiliaryTopLeftArea,
               let right = screen.auxiliaryTopRightArea {
                let w = max(0, right.minX - left.maxX)
                return (ceil(w), ceil(h))
            }
            if h > 0 {
                return (180, ceil(h))
            }
        }
        return (0, 0)
    }

    private func isNotched(_ screen: NSScreen) -> Bool {
        return notchDimensions(screen).height > 0
    }

    private func feishuWindowCenterNS() -> NSPoint? {
        guard let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else {
            return nil
        }
        let primaryHeight = NSScreen.screens.first?.frame.height ?? 956
        for win in list {
            let owner = (win[kCGWindowOwnerName as String] as? String) ?? ""
            let layer = (win[kCGWindowLayer as String] as? Int) ?? 0
            if layer != 0 { continue }
            let low = owner.lowercased()
            guard low.contains("lark") || low.contains("feishu") || owner.contains("飞书") else { continue }
            guard let bounds = win[kCGWindowBounds as String] as? [String: CGFloat],
                  let x = bounds["X"], let y = bounds["Y"],
                  let w = bounds["Width"], let h = bounds["Height"],
                  w >= 420, h >= 300 else { continue }
            let centerX = x + w / 2.0
            let centerNSY = primaryHeight - (y + h / 2.0)
            return NSPoint(x: centerX, y: centerNSY)
        }
        return nil
    }

    private func targetScreen() -> NSScreen {
        let screens = NSScreen.screens
        guard !screens.isEmpty else { return NSScreen.main! }

        switch screenPref {
        case .notchScreen:
            return screens.first(where: isBuiltIn) ?? screens[0]
        case .externalScreen:
            return screens.first(where: { !isBuiltIn($0) }) ?? screens[0]
        case .followFeishu:
            if let pt = feishuWindowCenterNS(),
               let matching = screens.first(where: { $0.frame.contains(pt) }) {
                return matching
            }
            // Prefer notched built-in screen by default when Feishu isn't visible
            if let notched = screens.first(where: { isNotched($0) }) {
                return notched
            }
            return NSScreen.main ?? screens[0]
        }
    }

    private func isBuiltIn(_ screen: NSScreen) -> Bool {
        guard let displayID = screen.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber else {
            return isNotched(screen)
        }
        return CGDisplayIsBuiltin(displayID.uint32Value) != 0
    }

    private func positionTopCenter(width: CGFloat, height: CGFloat) {
        let screen = targetScreen()
        let notched = isNotched(screen)
        let frame = screen.frame
        let x = round(frame.midX - width / 2.0)
        // Flush with absolute screen top edge on notched display; subtle gap below menu bar on non-notched
        let topOffset: CGFloat = notched ? 0 : 28
        let y = round(frame.maxY - height - topOffset)
        let nextFrame = NSRect(x: x, y: y, width: width, height: height)
        CATransaction.begin()
        CATransaction.setDisableActions(true)
        viewportWidth.constant = max(viewportWidth.constant, width)
        viewportHeight.constant = max(viewportHeight.constant, height)
        if nextFrame != panel.frame {
            panel.setFrame(nextFrame, display: false)
        }
        panel.contentView?.layoutSubtreeIfNeeded()
        CATransaction.commit()
    }

    // MARK: - JS Bridge
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let dict = message.body as? [String: Any],
              let type = dict["type"] as? String else { return }

        switch type {
        case "setIslandFrame":
            let w = CGFloat((dict["width"] as? NSNumber)?.doubleValue ?? 268)
            let h = CGFloat((dict["height"] as? NSNumber)?.doubleValue ?? 38)
            let mode = (dict["mode"] as? String) ?? currentMode
            let activate = (dict["activate"] as? Bool) ?? false

            if dict["trigger"] as? String == "hover", currentMode != mode {
                islandLogger.debug("event=island_mode_changed trigger=hover mode=\(mode, privacy: .public)")
            }
            currentMode = mode
            currentWidth = w
            currentHeight = h

            let screen = targetScreen()
            let notch = notchDimensions(screen)
            positionTopCenter(width: w, height: h)

            // Sync exact physical notch dimensions if Feishu moved between built-in and external displays
            evalJS("window.__fka && window.__fka.applyNotchMetrics(\(notch.width), \(notch.height));")

            if activate {
                panel.allowKeyFocus = true
                NSApp.activate(ignoringOtherApps: true)
                panel.makeKeyAndOrderFront(nil)
            } else {
                panel.allowKeyFocus = false
                if !panel.isVisible {
                    panel.orderFrontRegardless()
                }
            }
        case "focusInput":
            panel.allowKeyFocus = true
            NSApp.activate(ignoringOtherApps: true)
            panel.makeKeyAndOrderFront(nil)
        case "copyText":
            if let text = dict["text"] as? String {
                let pb = NSPasteboard.general
                pb.clearContents()
                pb.setString(text, forType: .string)
            }
        case "openLink":
            if let raw = dict["url"] as? String {
                openValidatedLink(raw)
            }
        case "openSettings":
            menuOpenConsole()
        case "syncMenuState":
            if let backend = dict["backend"] as? String {
                openaiMenuItem.state = (backend == "openai") ? .on : .off
                codexMenuItem.state = (backend == "codex") ? .on : .off
            }
            if let poll = dict["poll_enabled"] as? Bool {
                pollMenuItem.state = poll ? .on : .off
            }
            if let value = dict["screen_preference"] as? String,
               let preference = ScreenPreference(rawValue: value), preference != screenPref {
                screenPref = preference
                updateScreenMenuChecks()
            }
        default:
            break
        }
    }

    private func openValidatedLink(_ raw: String) {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed) else { return }
        if url.scheme == "http" || url.scheme == "https" {
            let host = (url.host ?? "").lowercased()
            guard host.hasSuffix("feishu.cn") || host.hasSuffix("larksuite.com") || host.hasSuffix("larkoffice.com") else {
                return
            }
            NSWorkspace.shared.open(url)
        } else if url.scheme == "file" {
            NSWorkspace.shared.activateFileViewerSelecting([url])
        }
    }

    // MARK: - Carbon Global Hotkeys
    private func registerGlobalHotkeys() {
        var eventSpec = EventTypeSpec(
            eventClass: OSType(kEventClassKeyboard),
            eventKind: UInt32(kEventHotKeyPressed)
        )

        InstallEventHandler(
            GetApplicationEventTarget(),
            { _, eventRef, _ -> OSStatus in
                var hotKeyID = EventHotKeyID()
                let status = GetEventParameter(
                    eventRef,
                    EventParamName(kEventParamDirectObject),
                    EventParamType(typeEventHotKeyID),
                    nil,
                    MemoryLayout<EventHotKeyID>.size,
                    nil,
                    &hotKeyID
                )
                if status == noErr {
                    DispatchQueue.main.async {
                        AppDelegate.shared?.handleHotKey(id: hotKeyID.id)
                    }
                }
                return noErr
            },
            1,
            &eventSpec,
            nil,
            nil
        )

        let modifiers: UInt32 = UInt32(optionKey | shiftKey)

        var ref1: EventHotKeyRef?
        let id1 = EventHotKeyID(signature: kHotkeySignature, id: kHotkeyClipboardID)
        RegisterEventHotKey(UInt32(kVK_ANSI_K), modifiers, id1, GetApplicationEventTarget(), 0, &ref1)
        hotKeyRefs.append(ref1)

        var ref2: EventHotKeyRef?
        let id2 = EventHotKeyID(signature: kHotkeySignature, id: kHotkeyQuickAskID)
        RegisterEventHotKey(UInt32(kVK_ANSI_J), modifiers, id2, GetApplicationEventTarget(), 0, &ref2)
        hotKeyRefs.append(ref2)
    }

    private func handleHotKey(id: UInt32) {
        if id == kHotkeyClipboardID {
            menuQueryClipboard()
        } else if id == kHotkeyQuickAskID {
            menuToggleIsland()
        }
    }

    private func evalJS(_ js: String) {
        webView.evaluateJavaScript(js, completionHandler: nil)
    }

    private func updateScreenMenuChecks() {
        screenFollowItem.state = (screenPref == .followFeishu) ? .on : .off
        screenNotchItem.state = (screenPref == .notchScreen) ? .on : .off
        screenExternalItem.state = (screenPref == .externalScreen) ? .on : .off
        let notch = notchDimensions(targetScreen())
        evalJS("window.__fka && window.__fka.setNotch(\(notch.width), \(notch.height));")
        positionTopCenter(width: currentWidth, height: currentHeight)
    }

    // MARK: - Menu Actions
    @objc private func menuToggleIsland() {
        if currentMode == "idle" {
            evalJS("window.__fka && window.__fka.openQuickAsk();")
        } else {
            evalJS("window.__fka && window.__fka.collapseIsland();")
        }
    }

    @objc private func menuQueryClipboard() {
        let clip = NSPasteboard.general.string(forType: .string) ?? ""
        let escaped = (try? String(data: JSONEncoder().encode(clip), encoding: .utf8)) ?? "\"\""
        evalJS("window.__fka && window.__fka.queryClipboard(\(escaped));")
    }

    @objc private func menuShowLatest() {
        evalJS("window.__fka && window.__fka.showLatest();")
    }

    @objc private func menuTogglePoll() {
        evalJS("window.__fka && window.__fka.togglePoll();")
    }

    @objc private func menuUseOpenAI() {
        evalJS("window.__fka && window.__fka.switchBackend('openai');")
    }

    @objc private func menuUseCodex() {
        evalJS("window.__fka && window.__fka.switchBackend('codex');")
    }

    @objc private func menuScreenFollow() {
        setScreenPreference(.followFeishu)
    }

    @objc private func menuScreenNotch() {
        setScreenPreference(.notchScreen)
    }

    @objc private func menuScreenExternal() {
        setScreenPreference(.externalScreen)
    }

    private func setScreenPreference(_ preference: ScreenPreference) {
        evalJS("window.__fka && window.__fka.setScreenPreference('\(preference.rawValue)');")
    }

    @objc private func menuOpenConsole() {
        guard let url = URL(string: "http://127.0.0.1:\(serverPort)/console") else { return }
        if consoleWindow == nil {
            let window = NSWindow(
                contentRect: NSRect(x: 0, y: 0, width: 910, height: 740),
                styleMask: [.titled, .closable, .miniaturizable, .resizable],
                backing: .buffered,
                defer: false
            )
            let consoleWebView = WKWebView(frame: .zero)
            window.title = "飞书相关知识"
            window.contentMinSize = NSSize(width: 620, height: 450)
            window.isReleasedWhenClosed = false
            window.contentView = consoleWebView
            window.center()
            window.setFrameAutosaveName("FKAConsole")
            consoleWindow = window
        }
        if let window = consoleWindow, let view = window.contentView as? WKWebView,
           !window.isVisible || (view.url == nil && !view.isLoading) {
            view.load(URLRequest(url: url))
        }
        NSApp.activate(ignoringOtherApps: true)
        consoleWindow?.makeKeyAndOrderFront(nil)
        islandLogger.info("console_window_opened")
    }

    @objc private func menuQuit() {
        NSApp.terminate(nil)
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.run()
