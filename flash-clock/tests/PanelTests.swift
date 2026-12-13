import AppKit

// Exercise AppKit layout and autosave on hidden panels with isolated defaults.
// Never start the application loop or issue requests to a time source.
@main
struct PanelTests {
    @MainActor
    static func main() {
        _ = NSApplication.shared
        let name = "TestClock-" + UUID().uuidString
        defer { NSWindow.removeFrame(usingName: name) }
        let controller = ClockController()
        let panel = controller.preparePanel(frameName: name)
        let face = panel.contentView!
        precondition(panel.styleMask.contains(.resizable))
        precondition(abs(panel.aspectRatio.width / panel.aspectRatio.height - 250.0/88) < 0.001)
        let buttons = face.subviews.compactMap { $0 as? NSButton }
        let digits = face.subviews.compactMap { $0 as? NSTextField }.prefix(2)
        precondition(buttons.count == 5 && digits.count == 2)
        // The network mode hides the local-only "系统时间" label.
        face.subviews.compactMap { $0 as? NSTextField }.last!.isHidden = true
        buttons[0].title = "北京时间"
        buttons[1].title = "399 ms"
        buttons[1].imagePosition = .imageLeft
        for (label, text) in zip(digits, ["23:59:59", ".999"]) { label.stringValue = text }
        for width in [200, 250, 500, 375] {
            let scale = CGFloat(width) / 250
            let size = NSSize(width: CGFloat(width), height: (88 * scale).rounded())
            panel.setFrame(NSRect(origin: NSPoint(x: 65, y: 100), size: size), display: false)
            face.layoutSubtreeIfNeeded()
            precondition(abs(digits.first!.font!.pointSize - 36 * scale) < 0.01)
            precondition(abs(face.layer!.backgroundColor!.alpha - 0.85) < 0.001)
            precondition(buttons[0].font!.pointSize == buttons[1].font!.pointSize)
            let tools = buttons.suffix(3)
            for button in tools {
                precondition(abs(button.frame.width - 23 * scale) < 0.01)
                precondition(abs(button.frame.midY - buttons[0].frame.midY) < 0.01)
            }
            for b in buttons {
                precondition(face.bounds.contains(b.frame) && b.image != nil)
                precondition(b.cell!.cellSize.width <= b.frame.width, "Clipped button: \(b.title)")
                let point = NSPoint(x: b.frame.midX, y: b.frame.midY)
                precondition(face.hitTest(face.convert(point, to: face.superview)) === b, "Missed \(b.frame)")
            }
            for (a, b) in zip(buttons, buttons.dropFirst()) { precondition(!a.frame.intersects(b.frame)) }
            for label in digits {
                let width = (label.stringValue as NSString).size(withAttributes: [.font: label.font!]).width
                precondition(width <= label.frame.width, "Clock text clipped")
            }
        }
        controller.windowDidEndLiveResize(Notification(name: NSWindow.didEndLiveResizeNotification))
        let saved = panel.frame
        panel.setFrameAutosaveName("")
        let other = ClockController()
        let restored = other.preparePanel(frameName: name)
        precondition(restored.frame.size == saved.size, "Restoring the frame must include the size")
        restored.setFrameAutosaveName("")
    }
}
