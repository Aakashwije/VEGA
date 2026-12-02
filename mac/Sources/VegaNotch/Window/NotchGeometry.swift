import AppKit
import CoreGraphics

/// Screen and camera-housing geometry describing where the VEGA notch island sits.
public struct NotchMetrics: Equatable, Sendable {
    public let screenFrame: CGRect
    public let hasPhysicalNotch: Bool
    public let notchWidth: CGFloat
    public let notchHeight: CGFloat
    public let topInset: CGFloat

    public init(
        screenFrame: CGRect,
        hasPhysicalNotch: Bool,
        notchWidth: CGFloat,
        notchHeight: CGFloat,
        topInset: CGFloat
    ) {
        self.screenFrame = screenFrame
        self.hasPhysicalNotch = hasPhysicalNotch
        self.notchWidth = notchWidth
        self.notchHeight = notchHeight
        self.topInset = topInset
    }

    public static let fallback = NotchMetrics(
        screenFrame: CGRect(x: 0, y: 0, width: 1440, height: 900),
        hasPhysicalNotch: false,
        notchWidth: 196,
        notchHeight: 34,
        topInset: 6
    )
}

/// Pure coordinate helpers for positioning the VEGA notch panel and hover hit rects.
public enum NotchGeometry {
    private static let fallbackNotchWidth: CGFloat = 196
    private static let fallbackNotchHeight: CGFloat = 34
    private static let floatingTopInset: CGFloat = 6

    /// Resolves notch dimensions for the given screen (defaulting to `NSScreen.main` or primary screen).
    @MainActor
    public static func metrics(for screen: NSScreen? = nil) -> NotchMetrics {
        guard let targetScreen = screen ?? NSScreen.main ?? NSScreen.screens.first else {
            return .fallback
        }

        let safeTop = targetScreen.safeAreaInsets.top
        let hasPhysicalNotch = safeTop > 0
        let notchHeight = hasPhysicalNotch ? safeTop : fallbackNotchHeight
        let topInset: CGFloat = hasPhysicalNotch ? 0 : floatingTopInset

        let notchWidth: CGFloat
        if hasPhysicalNotch,
           let topLeft = targetScreen.auxiliaryTopLeftArea,
           let topRight = targetScreen.auxiliaryTopRightArea {
            let gap = topRight.minX - topLeft.maxX
            if gap > 40, gap < targetScreen.frame.width {
                notchWidth = ceil(gap)
            } else {
                notchWidth = fallbackNotchWidth
            }
        } else {
            notchWidth = fallbackNotchWidth
        }

        return NotchMetrics(
            screenFrame: targetScreen.frame,
            hasPhysicalNotch: hasPhysicalNotch,
            notchWidth: notchWidth,
            notchHeight: notchHeight,
            topInset: topInset
        )
    }

    /// Computes the transparent panel frame anchored horizontally centered at the top edge of the screen.
    public static func panelFrame(
        for metrics: NotchMetrics,
        panelWidth: CGFloat,
        panelHeight: CGFloat
    ) -> CGRect {
        let originX = round(metrics.screenFrame.midX - panelWidth / 2)
        let originY = metrics.screenFrame.maxY - panelHeight - metrics.topInset
        return CGRect(x: originX, y: originY, width: panelWidth, height: panelHeight)
    }

    /// Computes the interactive hit rect in global AppKit screen coordinates for hover peek/expand and click-through.
    public static func hoverHitRect(
        for metrics: NotchMetrics,
        width: CGFloat,
        height: CGFloat
    ) -> CGRect {
        let originX = metrics.screenFrame.midX - width / 2
        let originY = metrics.screenFrame.maxY - height - metrics.topInset
        return CGRect(x: originX, y: originY, width: width, height: height)
    }
}
