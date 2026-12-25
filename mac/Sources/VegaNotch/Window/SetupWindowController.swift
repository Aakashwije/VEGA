import AppKit
import SwiftUI

/// Hosts the setup checklist in an ordinary titled window.
@MainActor
final class SetupWindowController {
    private static let shownKey = "SetupShown"

    private let model: SetupModel
    private var window: NSWindow?

    init(model: SetupModel) {
        self.model = model
    }

    /// Show the checklist on first launch, or whenever something VEGA needs is missing.
    func showIfNeeded() async {
        await model.refresh()
        if !UserDefaults.standard.bool(forKey: Self.shownKey) || !model.requiredReady {
            show()
        }
    }

    func show() {
        UserDefaults.standard.set(true, forKey: Self.shownKey)
        if window == nil {
            let view = SetupView(model: model) { [weak self] in self?.window?.close() }
            let win = NSWindow(contentViewController: NSHostingController(rootView: view))
            win.title = "VEGA Setup"
            win.styleMask = [.titled, .closable]
            win.titlebarAppearsTransparent = true
            win.isReleasedWhenClosed = false
            win.center()
            window = win
        }
        NSApp.activate()
        window?.makeKeyAndOrderFront(nil)
    }
}
