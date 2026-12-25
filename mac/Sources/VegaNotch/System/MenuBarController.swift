import AppKit
import Foundation
import VegaNotchCore

/// Manages the native macOS menu bar status item and dropdown controls for VEGA.
@MainActor
public final class MenuBarController: NSObject, NSMenuDelegate {
    private static let defaultDashboardURL = URL(string: "http://127.0.0.1:7777")!

    private let statusItem: NSStatusItem
    private let menu: NSMenu
    private let onToggleHUD: @MainActor () -> Void
    private weak var client: VegaClient?

    public var onShowSetup: (@MainActor () -> Void)?
    public var onRestartCore: (@MainActor () -> Void)?

    private let statusHeaderItem: NSMenuItem
    private let modelDetailItem: NSMenuItem
    private let toggleHUDItem: NSMenuItem
    private let pushToTalkItem: NSMenuItem
    private let wakeWordItem: NSMenuItem
    private let stopSpeakingItem: NSMenuItem
    private let openDashboardItem: NSMenuItem
    private let setupItem: NSMenuItem
    private let restartCoreItem: NSMenuItem
    private let quitItem: NSMenuItem

    public init(
        client: VegaClient? = nil,
        onToggleHUD: @escaping @MainActor () -> Void
    ) {
        self.client = client
        self.onToggleHUD = onToggleHUD
        self.statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        self.menu = NSMenu()

        self.statusHeaderItem = NSMenuItem(title: "VEGA · Core offline", action: nil, keyEquivalent: "")
        self.modelDetailItem = NSMenuItem(title: "", action: nil, keyEquivalent: "")
        self.toggleHUDItem = NSMenuItem(title: "Toggle Notch HUD (⌥Space)", action: nil, keyEquivalent: "")
        self.pushToTalkItem = NSMenuItem(title: "Push to Talk", action: nil, keyEquivalent: "")
        self.wakeWordItem = NSMenuItem(title: "“Hey Vega” Wake Word", action: nil, keyEquivalent: "")
        self.stopSpeakingItem = NSMenuItem(title: "Stop Speaking", action: nil, keyEquivalent: "")
        self.openDashboardItem = NSMenuItem(title: "Open Web Dashboard", action: nil, keyEquivalent: "")
        self.setupItem = NSMenuItem(title: "Setup & Status…", action: nil, keyEquivalent: ",")
        self.restartCoreItem = NSMenuItem(title: "Restart Core", action: nil, keyEquivalent: "")
        self.quitItem = NSMenuItem(title: "Quit VEGA", action: nil, keyEquivalent: "q")

        super.init()

        configureStatusButton()
        configureMenu()

        if let client {
            refresh(client: client)
        }
    }

    public convenience init(
        client: VegaClient? = nil,
        panelController: NotchPanelController
    ) {
        self.init(client: client) { [weak panelController] in
            panelController?.toggleExpanded()
        }
    }

    /// Updates menu item labels, enabled states, visibility, and checkmarks from the latest client state.
    public func refresh(client: VegaClient) {
        self.client = client

        if client.connected {
            statusHeaderItem.title = "VEGA · Connected"
        } else {
            statusHeaderItem.title = "VEGA · Core offline"
        }

        if let status = client.status {
            if let cloud = status.cloudModel, !cloud.isEmpty {
                modelDetailItem.title = "\(status.localModel) · \(cloud)"
            } else {
                modelDetailItem.title = status.localModel
            }
            modelDetailItem.isHidden = false
        } else {
            modelDetailItem.title = ""
            modelDetailItem.isHidden = true
        }

        pushToTalkItem.isEnabled = client.connected
        wakeWordItem.isEnabled = client.connected
        wakeWordItem.state = (client.voice?.wake == true) ? .on : .off

        let isSpeaking = client.orb == .speaking || client.voice?.state == "speaking"
        stopSpeakingItem.isHidden = !isSpeaking
        stopSpeakingItem.isEnabled = client.connected && isSpeaking
    }

    // MARK: - NSMenuDelegate

    public func menuWillOpen(_ menu: NSMenu) {
        if let client {
            refresh(client: client)
        }
    }

    // MARK: - Setup

    private func configureStatusButton() {
        guard let button = statusItem.button else { return }
        button.image = Self.makeTemplateIcon()
        button.imagePosition = .imageOnly
        button.toolTip = "VEGA"
        button.setAccessibilityLabel("VEGA")
    }

    private func configureMenu() {
        menu.autoenablesItems = false
        menu.delegate = self

        statusHeaderItem.isEnabled = false
        modelDetailItem.isEnabled = false
        modelDetailItem.isHidden = true

        toggleHUDItem.target = self
        toggleHUDItem.action = #selector(handleToggleHUD)

        pushToTalkItem.target = self
        pushToTalkItem.action = #selector(handlePushToTalk)

        wakeWordItem.target = self
        wakeWordItem.action = #selector(handleToggleWakeWord)

        stopSpeakingItem.target = self
        stopSpeakingItem.action = #selector(handleStopSpeaking)
        stopSpeakingItem.isHidden = true

        openDashboardItem.target = self
        openDashboardItem.action = #selector(handleOpenDashboard)

        setupItem.keyEquivalentModifierMask = [.command]
        setupItem.target = self
        setupItem.action = #selector(handleShowSetup)

        restartCoreItem.target = self
        restartCoreItem.action = #selector(handleRestartCore)

        quitItem.keyEquivalentModifierMask = [.command]
        quitItem.target = self
        quitItem.action = #selector(handleQuit)

        menu.addItem(statusHeaderItem)
        menu.addItem(modelDetailItem)
        menu.addItem(.separator())
        menu.addItem(toggleHUDItem)
        menu.addItem(pushToTalkItem)
        menu.addItem(wakeWordItem)
        menu.addItem(stopSpeakingItem)
        menu.addItem(.separator())
        menu.addItem(openDashboardItem)
        menu.addItem(setupItem)
        menu.addItem(restartCoreItem)
        menu.addItem(.separator())
        menu.addItem(quitItem)

        statusItem.menu = menu
    }

    // MARK: - Actions

    @objc private func handleToggleHUD() {
        onToggleHUD()
    }

    @objc private func handlePushToTalk() {
        client?.pushToTalk()
    }

    @objc private func handleToggleWakeWord() {
        client?.toggleWake()
    }

    @objc private func handleStopSpeaking() {
        client?.stopSpeaking()
    }

    @objc private func handleOpenDashboard() {
        let url = client?.baseURL ?? Self.defaultDashboardURL
        NSWorkspace.shared.open(url)
    }

    @objc private func handleShowSetup() {
        onShowSetup?()
    }

    @objc private func handleRestartCore() {
        onRestartCore?()
    }

    @objc private func handleQuit() {
        NSApp.terminate(nil)
    }

    // MARK: - Vector Template Icon

    /// Draws the VEGA 4-point star + orbital ring template icon (18x18pt), matching `assets/menubar-template.svg`.
    private static func makeTemplateIcon() -> NSImage {
        let size = NSSize(width: 18, height: 18)
        let image = NSImage(size: size, flipped: true) { rect in
            guard let ctx = NSGraphicsContext.current?.cgContext else { return false }

            ctx.saveGState()
            ctx.setAllowsAntialiasing(true)
            ctx.setShouldAntialias(true)

            let scale = min(rect.width, rect.height) / 64.0
            ctx.translateBy(x: rect.minX, y: rect.minY)
            ctx.scaleBy(x: scale, y: scale)

            let star = CGMutablePath()
            star.move(to: CGPoint(x: 32, y: 3))
            star.addCurve(
                to: CGPoint(x: 61, y: 32),
                control1: CGPoint(x: 33.6, y: 23.5),
                control2: CGPoint(x: 40.5, y: 30.4)
            )
            star.addCurve(
                to: CGPoint(x: 32, y: 61),
                control1: CGPoint(x: 40.5, y: 33.6),
                control2: CGPoint(x: 33.6, y: 40.5)
            )
            star.addCurve(
                to: CGPoint(x: 3, y: 32),
                control1: CGPoint(x: 30.4, y: 40.5),
                control2: CGPoint(x: 23.5, y: 33.6)
            )
            star.addCurve(
                to: CGPoint(x: 32, y: 3),
                control1: CGPoint(x: 23.5, y: 30.4),
                control2: CGPoint(x: 30.4, y: 23.5)
            )
            star.closeSubpath()

            // Orbital ring (r = 21, stroke-width = 5)
            ctx.setStrokeColor(NSColor.black.cgColor)
            ctx.setLineWidth(5)
            ctx.addEllipse(in: CGRect(x: 11, y: 11, width: 42, height: 42))
            ctx.strokePath()

            // Knockout mask around the 4-point star (stroke-width = 6)
            ctx.saveGState()
            ctx.setBlendMode(.clear)
            ctx.setLineWidth(6)
            ctx.setLineJoin(.round)
            ctx.addPath(star)
            ctx.strokePath()
            ctx.restoreGState()

            // Filled 4-point star
            ctx.setFillColor(NSColor.black.cgColor)
            ctx.addPath(star)
            ctx.fillPath()

            ctx.restoreGState()
            return true
        }
        image.isTemplate = true
        return image
    }
}
