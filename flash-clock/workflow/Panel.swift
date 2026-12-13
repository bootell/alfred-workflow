import AppKit

private let panelSize = NSSize(width: 250, height: 88)

private struct Palette {
    let light: Bool
    var background: NSColor {
        light ? NSColor(white: 1, alpha: 0.85)
              : NSColor(srgbRed: 0.075, green: 0.094, blue: 0.125, alpha: 0.85)
    }
    var text: NSColor { light ? NSColor(white: 0.09, alpha: 1) : .white }
    var secondary: NSColor { NSColor(white: light ? 0.26 : 0.76, alpha: 1) }
    var accent: NSColor {
        light ? NSColor(srgbRed: 0.0, green: 0.38, blue: 0.32, alpha: 1)
              : NSColor(srgbRed: 0.35, green: 0.91, blue: 0.76, alpha: 1)
    }
}

private extension CGRect {
    func scaled(_ factor: CGFloat) -> CGRect {
        applying(CGAffineTransform(scaleX: factor, y: factor))
    }
}

private final class Control: NSButton {
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
}

private final class ClockFace: NSView {
    private let major = NSTextField(labelWithString: "")
    private let minor = NSTextField(labelWithString: "")
    private var lastSecond: Int?
    private var lastMS: Int?
    override var mouseDownCanMoveWindow: Bool { true }

    // Let a drag on any part of the digits move the window.
    override func hitTest(_ point: NSPoint) -> NSView? {
        guard let view = super.hitTest(point) else { return nil }
        return view is NSButton ? view : self
    }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.cornerCurve = .continuous
        major.alignment = .right
        for label in [major, minor] {
            label.isSelectable = false
            addSubview(label)
        }
    }

    required init?(coder: NSCoder) { fatalError() }

    func apply(_ palette: Palette) {
        layer?.backgroundColor = palette.background.cgColor
        layer?.borderColor = palette.text.withAlphaComponent(0.16).cgColor
        major.textColor = palette.text
        minor.textColor = palette.accent
    }

    func layoutDigits(scale: CGFloat) {
        layer?.cornerRadius = 16 * scale
        layer?.borderWidth = scale
        major.font = .monospacedDigitSystemFont(ofSize: 36 * scale, weight: .semibold)
        minor.font = .monospacedDigitSystemFont(ofSize: 26 * scale, weight: .semibold)
        major.frame = NSRect(x: 13, y: 8, width: 161, height: 44).scaled(scale)
        minor.frame = NSRect(x: 173, y: 10, width: 76, height: 32).scaled(scale)
    }

    func display(_ timestamp: Double?, local: Bool) {
        guard let timestamp else {
            if major.stringValue != "--:--:--" {
                major.stringValue = "--:--:--"
                minor.stringValue = ".---"
                lastSecond = nil
                lastMS = nil
            }
            return
        }
        let total = Int(floor(timestamp * 1000))
        let second = total / 1000
        let ms = total % 1000
        if second != lastSecond {
            let offset = local ? TimeZone.autoupdatingCurrent.secondsFromGMT(for: Date(timeIntervalSince1970: timestamp)) : 28800
            let t = (second + offset) % 86400
            major.stringValue = String(format: "%02d:%02d:%02d", t / 3600, t / 60 % 60, t % 60)
            lastSecond = second
        }
        if ms != lastMS {
            minor.stringValue = String(format: ".%03d", ms)
            lastMS = ms
        }
    }
}

final class ClockController: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private let panel = NSPanel(contentRect: NSRect(origin: .zero, size: panelSize),
                                styleMask: [.borderless, .nonactivatingPanel, .resizable],
                                backing: .buffered, defer: false)
    private let face = ClockFace(frame: NSRect(origin: .zero, size: panelSize))
    private let sourceButton = Control()
    private let pin = Control()
    private let theme = Control()
    private let closeButton = Control()
    private var palette = Palette(light: UserDefaults.standard.bool(forKey: "lightTheme"))
    private var scale: CGFloat { face.bounds.width / panelSize.width }
    private let latencyButton = Control()
    private let systemLabel = NSTextField(labelWithString: "系统时间")
    private let dot = NSView()
    private var source = Source(rawValue: UserDefaults.standard.string(forKey: "source") ?? "") ?? .local
    private var pinned = true
    private var clock = ClockState()
    private var task: Task<Void, Never>?
    private var lastSignal: ClockState.Signal?

    func preparePanel(frameName: String) -> NSPanel {
        panel.title = "悬浮时钟"
        panel.minSize = NSSize(width: panelSize.width * 0.8, height: panelSize.height * 0.8)
        panel.aspectRatio = panelSize
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.hidesOnDeactivate = false
        panel.isReleasedWhenClosed = false
        panel.isMovableByWindowBackground = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        panel.contentView = face
        if let screen = NSScreen.main?.visibleFrame {
            panel.setFrameTopLeftPoint(NSPoint(x: screen.maxX - panelSize.width - 24, y: screen.maxY - 24))
        }
        panel.setFrameAutosaveName(frameName)
        if !NSScreen.screens.contains(where: { $0.visibleFrame.contains(panel.frame) }) {
            panel.center()
        }
        dot.wantsLayer = true
        face.addSubview(dot)
        configure(sourceButton, label: "选择时间源", action: #selector(menu))
        sourceButton.imagePosition = .imageRight
        configure(latencyButton, label: "重新校时", action: #selector(sync))
        latencyButton.alignment = .left
        face.addSubview(systemLabel)
        configure(theme, label: "切换主题", action: #selector(toggleTheme))
        configure(pin, label: "取消置顶", action: #selector(togglePin))
        configure(closeButton, label: "关闭时钟", action: #selector(quit))
        panel.delegate = self
        panel.level = .floating
        layoutPanel()
        applyTheme()
        return panel
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        _ = preparePanel(frameName: "FlashClockPosition")
        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(woke),
            name: NSWorkspace.didWakeNotification, object: nil)
        restart()
        panel.orderFrontRegardless()
        let timer = Timer(timeInterval: 1.0 / 60, target: self, selector: #selector(tick),
                          userInfo: nil, repeats: true)
        RunLoop.main.add(timer, forMode: .common)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        panel.orderFrontRegardless()
        return true
    }

    private func image(_ symbol: String, size: CGFloat) -> NSImage? {
        NSImage(systemSymbolName: symbol, accessibilityDescription: nil)?
            .withSymbolConfiguration(.init(pointSize: size * scale, weight: .medium))
    }

    private func configure(_ b: NSButton, label: String, action: Selector) {
        b.title = ""
        b.imagePosition = .imageOnly
        b.isBordered = false
        b.setAccessibilityLabel(label)
        b.target = self
        b.action = action
        face.addSubview(b)
    }

    // Recompute from the original geometry, never from the last rounded frame.
    private func layoutPanel() {
        let s = scale
        face.layoutDigits(scale: s)
        let headerSize = 11.5 * s
        dot.frame = NSRect(x: 15, y: 64.5, width: 6, height: 6).scaled(s)
        dot.layer?.cornerRadius = 3 * s
        sourceButton.frame = NSRect(x: 23, y: 55, width: 65, height: 25).scaled(s)
        sourceButton.font = .systemFont(ofSize: headerSize, weight: .medium)
        sourceButton.image = image("chevron.down", size: 8)
        latencyButton.frame = NSRect(x: 100, y: 55, width: 69, height: 25).scaled(s)
        latencyButton.font = .monospacedDigitSystemFont(ofSize: headerSize, weight: .regular)
        latencyButton.image = image("arrow.left.arrow.right", size: 9)
        systemLabel.font = .systemFont(ofSize: headerSize)
        systemLabel.frame = NSRect(x: 100, y: 60, width: 69, height: 15).scaled(s)
        for (index, button) in [theme, pin, closeButton].enumerated() {
            button.frame = NSRect(x: 169 + 23 * index, y: 55, width: 23, height: 25).scaled(s)
        }
        updateToolbarIcons()
    }

    private func updateToolbarIcons() {
        // SF Symbols have different ink heights at the same point size.
        theme.image = palette.light ? image("moon", size: 11) : image("sun.max", size: 10.5)
        pin.image = image(pinned ? "pin.fill" : "pin", size: 10)
        closeButton.image = image("xmark", size: 13)
    }

    func windowDidResize(_ notification: Notification) {
        layoutPanel()
    }

    func windowDidEndLiveResize(_ notification: Notification) {
        panel.saveFrame(usingName: panel.frameAutosaveName)
    }

    private func applyTheme() {
        panel.appearance = NSAppearance(named: palette.light ? .aqua : .darkAqua)
        face.apply(palette)
        sourceButton.contentTintColor = palette.text
        systemLabel.textColor = palette.secondary
        for b in [latencyButton, theme, pin, closeButton] {
            b.contentTintColor = palette.secondary
        }
        updateToolbarIcons()
        theme.setAccessibilityLabel(palette.light ? "切换到深色" : "切换到浅色")
        if source == .local || lastSignal == .synced {
            dot.layer?.backgroundColor = palette.accent.cgColor
        }
    }

    @objc private func toggleTheme() {
        palette = Palette(light: !palette.light)
        UserDefaults.standard.set(palette.light, forKey: "lightTheme")
        applyTheme()
    }

    @objc private func menu() {
        let menu = NSMenu()
        for choice in Source.allCases {
            let item = menu.addItem(withTitle: choice.title, action: #selector(choose(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = choice.rawValue
            item.state = source == choice ? .on : .off
        }
        menu.popUp(positioning: nil, at: NSPoint(x: 8 * scale, y: sourceButton.frame.minY), in: face)
    }

    @objc private func choose(_ item: NSMenuItem) {
        guard let key = item.representedObject as? String, let choice = Source(rawValue: key),
              choice != source else { return }
        source = choice
        UserDefaults.standard.set(key, forKey: "source")
        restart()
    }

    @objc private func togglePin() {
        pinned.toggle()
        panel.level = pinned ? .floating : .normal
        updateToolbarIcons()
        pin.setAccessibilityLabel(pinned ? "取消置顶" : "置顶")
    }

    @objc private func quit() {
        panel.saveFrame(usingName: panel.frameAutosaveName)
        NSApp.terminate(nil)
    }
    @objc private func woke(_ notification: Notification) {
        // Keep the last reading across sleep. Discard only the in-flight request.
        task?.cancel()
        task = nil
        sync()
        tick()
    }

    private func restart() {
        task?.cancel()
        task = nil
        clock = ClockState()
        lastSignal = nil
        sourceButton.title = source.title
        systemLabel.isHidden = source != .local
        latencyButton.isHidden = source == .local
        face.display(nil, local: false)
        sync()
        tick()
    }

    private func setStatus(_ text: String, latency: Bool = false) {
        latencyButton.imagePosition = latency ? .imageLeft : .noImage
        latencyButton.title = text
        let detail = latency ? "网络往返耗时 " + text : text
        latencyButton.setAccessibilityLabel(detail + "，重新校时")
    }

    @objc private func sync() {
        guard task == nil else { return }
        if source == .local {
            dot.layer?.backgroundColor = palette.accent.cgColor
            return
        }
        latencyButton.isEnabled = false
        if clock.sample == nil {
            setStatus("校时中…")
            dot.layer?.backgroundColor = NSColor.systemOrange.cgColor
            lastSignal = nil
        }
        let requested = source
        task = Task { @MainActor in
            let reading = await Sync.fetch(requested)
            guard !Task.isCancelled, requested == source else { return }
            let now = uptime()
            task = nil
            latencyButton.isEnabled = true
            clock.finishSync(reading, at: now)
            if let reading {
                setStatus("\(Int((reading.delay * 1000).rounded())) ms", latency: true)
            } else if clock.sample == nil {
                setStatus("未同步")
            }
            tick()
        }
    }

    @objc private func tick() {
        if source == .local {
            face.display(Date().timeIntervalSince1970, local: true)
            return
        }
        let now = uptime()
        if now >= clock.nextSync && task == nil { sync() }
        if clock.sample != nil || task == nil {
            let signal = clock.signal(at: now)
            if signal != lastSignal {
                lastSignal = signal
                switch signal {
                case .synced: dot.layer?.backgroundColor = palette.accent.cgColor
                case .retrying: dot.layer?.backgroundColor = NSColor.systemOrange.cgColor
                case .stale: dot.layer?.backgroundColor = NSColor.systemRed.cgColor
                }
            }
        }
        face.display(clock.time(at: now), local: false)
    }
}
