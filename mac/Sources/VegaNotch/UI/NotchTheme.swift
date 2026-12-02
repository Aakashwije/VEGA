import SwiftUI
import VegaNotchCore

public extension Color {
    init(hex: UInt32, alpha: Double = 1.0) {
        let r = Double((hex >> 16) & 0xFF) / 255.0
        let g = Double((hex >> 8) & 0xFF) / 255.0
        let b = Double(hex & 0xFF) / 255.0
        self.init(.sRGB, red: r, green: g, blue: b, opacity: alpha)
    }
}

public enum NotchTheme {
    // MARK: - Core VEGA Palette
    public static let void = Color(hex: 0x05070D)
    public static let obsidian = Color(hex: 0x0A0E18)
    public static let surface = Color(hex: 0x111827)
    public static let starBlue = Color(hex: 0x7CC4FF)
    public static let cyan = Color(hex: 0x54E8FF)
    public static let ember = Color(hex: 0xFFB86B)
    public static let danger = Color(hex: 0xFF8A8A)
    public static let textPrimary = Color(hex: 0xEEF2FA)
    public static let textSecondary = Color(hex: 0xBAC6DA)
    public static let textMuted = Color(hex: 0x7E8CA6)

    // MARK: - Extended Accent & Glass Tones
    public static let speakingViolet = Color(hex: 0x9E9CFF)
    public static let offlineSlate = Color(hex: 0x9C6B78)
    public static let emerald = Color(hex: 0x6EE7B7)
    public static let hardwareBlack = Color(hex: 0x000000)

    public static let hairline = Color.white.opacity(0.09)
    public static let subtleFill = Color.white.opacity(0.055)
    public static let hoverFill = Color.white.opacity(0.11)

    // MARK: - State Accents
    public static func accentColor(for state: OrbState) -> Color {
        switch state {
        case .idle, .thinking:
            return starBlue
        case .deep:
            return ember
        case .listening:
            return cyan
        case .speaking:
            return speakingViolet
        case .offline:
            return offlineSlate
        }
    }

    public static func secondaryAccent(for state: OrbState) -> Color {
        switch state {
        case .idle:
            return Color(hex: 0x4A86E8)
        case .thinking:
            return cyan
        case .deep:
            return Color(hex: 0xFF7B54)
        case .listening:
            return starBlue
        case .speaking:
            return starBlue
        case .offline:
            return danger.opacity(0.55)
        }
    }

    // MARK: - Motion Springs
    public static let notchSpring = Animation.spring(
        response: 0.42,
        dampingFraction: 0.78,
        blendDuration: 0.1
    )

    public static let snappySpring = Animation.spring(
        response: 0.3,
        dampingFraction: 0.82
    )

    public static let microSpring = Animation.spring(
        response: 0.24,
        dampingFraction: 0.86
    )
}

/// Authentic MacBook liquid-glass notch extension silhouette when `hasPhysicalNotch == true`,
/// or a floating continuous Dynamic Pill capsule when `hasPhysicalNotch == false`.
public struct NotchShape: Shape, Sendable {
    public var topEarRadius: CGFloat
    public var bottomRadius: CGFloat
    public var hasPhysicalNotch: Bool

    public init(
        topEarRadius: CGFloat = 12,
        bottomRadius: CGFloat = 18,
        hasPhysicalNotch: Bool = true
    ) {
        self.topEarRadius = topEarRadius
        self.bottomRadius = bottomRadius
        self.hasPhysicalNotch = hasPhysicalNotch
    }

    public var animatableData: AnimatablePair<CGFloat, CGFloat> {
        get { AnimatablePair(topEarRadius, bottomRadius) }
        set {
            topEarRadius = newValue.first
            bottomRadius = newValue.second
        }
    }

    public func path(in rect: CGRect) -> Path {
        guard rect.width > 1, rect.height > 1 else {
            return Path(rect)
        }

        if !hasPhysicalNotch {
            let clamped = min(bottomRadius, rect.height / 2, rect.width / 2)
            return RoundedRectangle(cornerRadius: clamped, style: .continuous).path(in: rect)
        }

        let ear = max(0, min(topEarRadius, rect.width * 0.16, rect.height * 0.45))
        let bodyWidth = max(2, rect.width - ear * 2)
        let br = max(0, min(bottomRadius, bodyWidth * 0.48, rect.height - ear))

        // Continuous Apple-style curve control factors
        let earOuterCtrl: CGFloat = 0.62
        let earInnerCtrl: CGFloat = 0.38
        let cornerCtrl: CGFloat = 0.42

        let minX = rect.minX
        let maxX = rect.maxX
        let minY = rect.minY
        let maxY = rect.maxY

        var path = Path()

        // Start flush at the top-left outer ear tip along the display bezel
        path.move(to: CGPoint(x: minX, y: minY))

        // Left concave top shoulder curving smoothly into the vertical side wall
        if ear > 0.01 {
            path.addCurve(
                to: CGPoint(x: minX + ear, y: minY + ear),
                control1: CGPoint(x: minX + ear * earOuterCtrl, y: minY),
                control2: CGPoint(x: minX + ear, y: minY + ear * earInnerCtrl)
            )
        }

        // Left vertical edge
        path.addLine(to: CGPoint(x: minX + ear, y: maxY - br))

        // Bottom-left continuous rounded corner
        path.addCurve(
            to: CGPoint(x: minX + ear + br, y: maxY),
            control1: CGPoint(x: minX + ear, y: maxY - br * cornerCtrl),
            control2: CGPoint(x: minX + ear + br * cornerCtrl, y: maxY)
        )

        // Bottom horizontal edge
        path.addLine(to: CGPoint(x: maxX - ear - br, y: maxY))

        // Bottom-right continuous rounded corner
        path.addCurve(
            to: CGPoint(x: maxX - ear, y: maxY - br),
            control1: CGPoint(x: maxX - ear - br * cornerCtrl, y: maxY),
            control2: CGPoint(x: maxX - ear, y: maxY - br * cornerCtrl)
        )

        // Right vertical edge
        path.addLine(to: CGPoint(x: maxX - ear, y: minY + ear))

        // Right concave top shoulder flaring back out to the top bezel
        if ear > 0.01 {
            path.addCurve(
                to: CGPoint(x: maxX, y: minY),
                control1: CGPoint(x: maxX - ear, y: minY + ear * earInnerCtrl),
                control2: CGPoint(x: maxX - ear * earOuterCtrl, y: minY)
            )
        }

        path.closeSubpath()
        return path
    }
}
