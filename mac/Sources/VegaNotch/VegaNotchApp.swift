import AppKit
import Observation
import SwiftUI
import VegaNotchCore

@main
@MainActor
final class VegaNotchAppDelegate: NSObject, NSApplicationDelegate {
    private let client = VegaClient()
    private let panelController = NotchPanelController()
    private var menuBar: MenuBarController?
    private var hotkey: GlobalHotkey?
    private var observing = false
    private lazy var supervisor = CoreSupervisor(baseURL: client.baseURL)
    private lazy var setupModel = SetupModel(supervisor: supervisor, client: client)
    private lazy var setupWindow = SetupWindowController(model: setupModel)

    static func main() {
        let app = NSApplication.shared
        let delegate = VegaNotchAppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.accessory)
        app.run()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let rootView = NotchIslandView(
            client: client,
            controller: panelController,
            onOpenDashboard: { [weak self] in
                guard let self else { return }
                NSWorkspace.shared.open(self.client.baseURL)
            }
        )

        panelController.attach(rootView: rootView)

        menuBar = MenuBarController(client: client, panelController: panelController)
        menuBar?.onShowSetup = { [weak self] in self?.setupWindow.show() }
        menuBar?.onRestartCore = { [weak self] in self?.setupModel.restartCore() }

        hotkey = GlobalHotkey { [weak self] in
            self?.panelController.toggleExpanded()
        }

        client.start()
        observing = true
        observeClientChanges()

        Task {
            await supervisor.ensureRunning()
            await setupWindow.showIfNeeded()
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        observing = false
        hotkey?.unregister()
        client.stop()
        supervisor.stop()
        panelController.teardown()
    }

    /// Bridges @Observable VegaClient state changes into the AppKit panel & menu bar controllers.
    private func observeClientChanges() {
        guard observing else { return }
        withObservationTracking {
            let orb = client.orb
            let hasApprovals = !client.approvals.isEmpty
            _ = client.connected
            _ = client.status
            _ = client.voice

            panelController.syncWithVegaState(orb: orb, hasApprovals: hasApprovals)
            menuBar?.refresh(client: client)
        } onChange: { [weak self] in
            Task { @MainActor [weak self] in
                self?.observeClientChanges()
            }
        }
    }
}
