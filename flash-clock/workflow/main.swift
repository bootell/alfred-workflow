import AppKit

let app = NSApplication.shared
private let controller = ClockController()
app.delegate = controller
app.setActivationPolicy(.accessory)
app.run()
