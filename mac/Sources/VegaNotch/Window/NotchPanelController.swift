import AppKit
import Observation
import SwiftUI
import VegaNotchCore

/// Borderless, non-activating floating panel that hovers above the menu bar / notch bezel.
final class NotchPanel: NSPanel {
    var allowsKeyFocus: Bool = false

    override var canBecomeKey: Bool { allowsKeyFocus }
    override var canBecomeMain: Bool { false }

    init(contentRect: CGRect) {
        super.init(
            contentRect: contentRect,
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )

        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        level = NSWindow.Level(rawValue: NSWindow.Level.statusBar.rawValue + 3)
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        ignoresMouseEvents = false
        isMovable = false
        isReleasedWhenClosed = false
        hidesOnDeactivate = false
        isFloatingPanel = true
        acceptsMouseMovedEvents = true
        animationBehavior = .none
        titleVisibility = .hidden
        titlebarAppearsTransparent = true
    }
}

/// Coordinates the floating notch panel lifecycle, dynamic click-through hit-testing,
/// hover peek/auto-collapse, and VEGA state synchronization.
@Observable
@MainActor
public final class NotchPanelController {
    public static let panelWidth: CGFloat = 540
    public static let panelHeight: CGFloat = 460
    private static let peekCollapseDelay: Duration = .milliseconds(350)

    public var presentation: NotchPresentation = .compact {
        didSet {
            guard presentation != oldValue else { return }
            syncPanelInteractivity()
        }
    }

    public var metrics: NotchMetrics
    public var isHovering: Bool = false

    private let panel: NotchPanel
    private var hostingView: NSView?
    private var globalMonitor: Any?
    private var localMonitor: Any?
    private var screenObserver: NSObjectProtocol?
    private var collapseTask: Task<Void, Never>?

    private var isVegaActive: Bool = false
    private var hasPendingApprovals: Bool = false

    public init(screen: NSScreen? = nil) {
        let initialMetrics = NotchGeometry.metrics(for: screen)
        self.metrics = initialMetrics
        let frame = NotchGeometry.panelFrame(
            for: initialMetrics,
            panelWidth: Self.panelWidth,
            panelHeight: Self.panelHeight
        )
        self.panel = NotchPanel(contentRect: frame)
    }

    /// Embeds a SwiftUI root view in the floating notch panel, displays it, and activates tracking monitors.
    public func attach<Content: View>(rootView: Content) {
        let hosting = NSHostingView(rootView: rootView)
        hosting.sizingOptions = []
        hosting.wantsLayer = true
        hosting.layer?.backgroundColor = NSColor.clear.cgColor
        hosting.frame = CGRect(origin: .zero, size: CGSize(width: Self.panelWidth, height: Self.panelHeight))
        hosting.autoresizingMask = [.width, .height]

        panel.contentView = hosting
        hostingView = hosting

        reposition(for: nil)
        panel.orderFrontRegardless()
        installMonitorsIfNeeded()
        installScreenObserverIfNeeded()
        updateMousePassthrough(at: NSEvent.mouseLocation)
    }

    /// Removes global/local monitors and notification observers cleanly.
    public func teardown() {
        collapseTask?.cancel()
        collapseTask = nil

        if let globalMonitor {
            NSEvent.removeMonitor(globalMonitor)
            self.globalMonitor = nil
        }
        if let localMonitor {
            NSEvent.removeMonitor(localMonitor)
            self.localMonitor = nil
        }
        if let screenObserver {
            NotificationCenter.default.removeObserver(screenObserver)
            self.screenObserver = nil
        }
    }

    /// Toggles between the full `.expanded` HUD and `.compact` mode.
    public func toggleExpanded() {
        if presentation == .expanded {
            collapse()
        } else {
            expand()
        }
    }

    /// Expands the HUD and activates keyboard focus so the Quick Ask field can receive input immediately.
    public func expand() {
        cancelCollapseTimer()
        presentation = .expanded
        panel.allowsKeyFocus = true
        updateMousePassthrough(at: NSEvent.mouseLocation)
        NSApp.activate(ignoringOtherApps: true)
        panel.makeKeyAndOrderFront(nil)
    }

    /// Collapses the HUD back to `.compact` and resigns key window focus.
    public func collapse() {
        cancelCollapseTimer()
        panel.allowsKeyFocus = false
        if panel.isKeyWindow {
            panel.resignKey()
        }
        presentation = .compact
        updateMousePassthrough(at: NSEvent.mouseLocation)
    }

    /// Syncs notch presentation with live VEGA orb activity and pending shell approvals.
    public func syncWithVegaState(orb: OrbState, hasApprovals: Bool) {
        isVegaActive = orb.isActive
        hasPendingApprovals = hasApprovals

        if hasApprovals {
            cancelCollapseTimer()
            if presentation != .expanded {
                presentation = .approval
            }
        } else {
            if presentation == .approval {
                presentation = (orb.isActive || isHovering) ? .peek : .compact
            } else if orb.isActive {
                cancelCollapseTimer()
                if presentation == .compact {
                    presentation = .peek
                }
            } else if presentation == .peek && !isHovering {
                schedulePeekCollapse()
            }
        }

        updateMousePassthrough(at: NSEvent.mouseLocation)
    }

    /// Recalculates screen metrics and repositions the notch panel on display configuration changes.
    public func reposition(for screen: NSScreen? = nil) {
        metrics = NotchGeometry.metrics(for: screen)
        let frame = NotchGeometry.panelFrame(
            for: metrics,
            panelWidth: Self.panelWidth,
            panelHeight: Self.panelHeight
        )
        panel.setFrame(frame, display: true)
        updateMousePassthrough(at: NSEvent.mouseLocation)
    }

    /// Returns the active interactive rect in global AppKit screen coordinates for a given presentation.
    public func activeHitRect(for mode: NotchPresentation? = nil) -> CGRect {
        let target = mode ?? presentation
        let size: CGSize
        switch target {
        case .compact:
            size = CGSize(
                width: max(metrics.notchWidth + 24, 224),
                height: metrics.notchHeight + 8
            )
        case .peek:
            size = CGSize(
                width: max(metrics.notchWidth + 148, 340),
                height: metrics.notchHeight + 12
            )
        case .expanded:
            size = CGSize(width: 480, height: 410)
        case .approval:
            size = CGSize(width: 480, height: 240)
        }
        return NotchGeometry.hoverHitRect(for: metrics, width: size.width, height: size.height)
    }

    // MARK: - Event Monitoring & Click-Through

    private func installMonitorsIfNeeded() {
        if globalMonitor == nil {
            globalMonitor = NSEvent.addGlobalMonitorForEvents(
                matching: [.mouseMoved, .leftMouseDown]
            ) { [weak self] event in
                let isLeftClick = event.type == .leftMouseDown
                let location = NSEvent.mouseLocation
                Task { @MainActor [weak self] in
                    self?.handlePointerEvent(at: location, isLeftClick: isLeftClick)
                }
            }
        }

        if localMonitor == nil {
            localMonitor = NSEvent.addLocalMonitorForEvents(
                matching: [.mouseMoved, .leftMouseDown]
            ) { [weak self] event in
                let isLeftClick = event.type == .leftMouseDown
                let location = NSEvent.mouseLocation
                Task { @MainActor [weak self] in
                    self?.handlePointerEvent(at: location, isLeftClick: isLeftClick)
                }
                return event
            }
        }
    }

    private func installScreenObserverIfNeeded() {
        guard screenObserver == nil else { return }
        screenObserver = NotificationCenter.default.addObserver(
            forName: NSApplication.didChangeScreenParametersNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.reposition(for: nil)
            }
        }
    }

    private func handlePointerEvent(at location: CGPoint, isLeftClick: Bool) {
        let hitRect = activeHitRect()
        let inside = Self.isPoint(location, inside: hitRect)

        if isLeftClick {
            if presentation == .expanded && !inside {
                collapse()
            } else {
                panel.ignoresMouseEvents = !inside
            }
            return
        }

        // Mouse moved
        if inside {
            cancelCollapseTimer()
            panel.ignoresMouseEvents = false
            if !isHovering {
                isHovering = true
            }
            if presentation == .compact {
                presentation = .peek
            }
        } else {
            panel.ignoresMouseEvents = true
            if isHovering {
                isHovering = false
            }
            if presentation == .peek && !isVegaActive && !hasPendingApprovals {
                schedulePeekCollapse()
            }
        }
    }

    private func syncPanelInteractivity() {
        if presentation != .expanded {
            panel.allowsKeyFocus = false
            if panel.isKeyWindow {
                panel.resignKey()
            }
        }
        updateMousePassthrough(at: NSEvent.mouseLocation)
    }

    private func updateMousePassthrough(at location: CGPoint) {
        let inside = Self.isPoint(location, inside: activeHitRect())
        panel.ignoresMouseEvents = !inside
    }

    private func schedulePeekCollapse() {
        cancelCollapseTimer()
        collapseTask = Task { @MainActor [weak self] in
            do {
                try await Task.sleep(for: Self.peekCollapseDelay)
            } catch {
                return
            }
            guard let self else { return }
            if self.presentation == .peek && !self.isHovering && !self.isVegaActive && !self.hasPendingApprovals {
                self.presentation = .compact
            }
        }
    }

    private func cancelCollapseTimer() {
        collapseTask?.cancel()
        collapseTask = nil
    }

    /// Uses closed-edge bounds so a cursor pushed flush against the top edge (`y == maxY`) still hits.
    private static func isPoint(_ point: CGPoint, inside rect: CGRect) -> Bool {
        point.x >= rect.minX &&
        point.x <= rect.maxX &&
        point.y >= rect.minY &&
        point.y <= rect.maxY
    }
}
