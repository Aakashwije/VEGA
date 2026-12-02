import SwiftUI
import VegaNotchCore

/// Top-centered morphing Dynamic Island × J.A.R.V.I.S. container rendered inside `NotchPanel`.
public struct NotchIslandView: View {
    public let client: VegaClient
    public let controller: NotchPanelController
    public let onOpenDashboard: () -> Void

    public init(
        client: VegaClient,
        controller: NotchPanelController,
        onOpenDashboard: @escaping () -> Void
    ) {
        self.client = client
        self.controller = controller
        self.onOpenDashboard = onOpenDashboard
    }

    private var metrics: NotchMetrics { controller.metrics }
    private var presentation: NotchPresentation { controller.presentation }
    private var hasPhysicalNotch: Bool { metrics.hasPhysicalNotch }

    private var activeAccent: Color {
        presentation == .approval
            ? NotchTheme.ember
            : NotchTheme.accentColor(for: client.orb)
    }

    private var islandWidth: CGFloat {
        switch presentation {
        case .compact:
            return metrics.notchWidth + (hasPhysicalNotch ? 18 : 26)
        case .peek:
            return max(metrics.notchWidth + 150, 336)
        case .expanded:
            return 468
        case .approval:
            return 468
        }
    }

    private var islandHeight: CGFloat {
        switch presentation {
        case .compact:
            return metrics.notchHeight
        case .peek:
            return metrics.notchHeight + 6
        case .expanded:
            return 380
        case .approval:
            return 215
        }
    }

    private var topEarRadius: CGFloat {
        guard hasPhysicalNotch else { return 0 }
        switch presentation {
        case .compact: return 7
        case .peek: return 11
        case .expanded: return 14
        case .approval: return 14
        }
    }

    private var bottomRadius: CGFloat {
        switch presentation {
        case .compact:
            return hasPhysicalNotch ? 12 : (metrics.notchHeight * 0.5)
        case .peek:
            return hasPhysicalNotch ? 16 : ((metrics.notchHeight + 6) * 0.5)
        case .expanded:
            return 26
        case .approval:
            return 24
        }
    }

    private var notchShape: NotchShape {
        NotchShape(
            topEarRadius: topEarRadius,
            bottomRadius: bottomRadius,
            hasPhysicalNotch: hasPhysicalNotch
        )
    }

    private var isDropDown: Bool {
        presentation == .expanded || presentation == .approval
    }

    public var body: some View {
        ZStack(alignment: .top) {
            islandSurface

            Group {
                switch presentation {
                case .compact:
                    compactContent
                        .transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .top)))
                case .peek:
                    peekContent
                        .transition(.opacity.combined(with: .scale(scale: 0.97, anchor: .top)))
                case .expanded:
                    NotchExpandedView(
                        client: client,
                        controller: controller,
                        onOpenDashboard: onOpenDashboard
                    )
                    .transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .top)))
                case .approval:
                    if let approval = client.approvals.first {
                        NotchApprovalView(
                            approval: approval,
                            client: client,
                            controller: controller
                        )
                        .transition(.opacity.combined(with: .scale(scale: 0.96, anchor: .top)))
                    } else {
                        Color.clear
                    }
                }
            }
            .frame(width: islandWidth, height: islandHeight, alignment: .top)
        }
        .frame(width: islandWidth, height: islandHeight, alignment: .top)
        .clipShape(notchShape)
        .overlay {
            notchShape
                .stroke(rimGradient, lineWidth: isDropDown ? 1.05 : 0.85)
                .allowsHitTesting(false)
        }
        .shadow(
            color: Color.black.opacity(isDropDown ? 0.58 : (presentation == .peek ? 0.42 : 0.28)),
            radius: isDropDown ? 26 : (presentation == .peek ? 14 : 6),
            x: 0,
            y: isDropDown ? 14 : 4
        )
        .shadow(
            color: activeAccent.opacity(ambientGlowOpacity),
            radius: presentation == .approval ? 24 : (isDropDown ? 18 : 10),
            x: 0,
            y: presentation == .approval ? 6 : 2
        )
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .animation(NotchTheme.notchSpring, value: presentation)
        .animation(NotchTheme.snappySpring, value: client.orb)
        .animation(NotchTheme.snappySpring, value: controller.isHovering)
        .animation(NotchTheme.snappySpring, value: client.connected)
    }

    // MARK: - Obsidian Glass Surface & Rim

    private var islandSurface: some View {
        ZStack {
            // Pure hardware-matched black base so notched Macs seamlessly extend the bezel
            NotchTheme.hardwareBlack

            // Deep liquid-obsidian volumetric depth when expanded or showing approval
            if isDropDown {
                LinearGradient(
                    stops: [
                        .init(color: NotchTheme.hardwareBlack, location: 0.0),
                        .init(color: NotchTheme.void.opacity(0.96), location: hasPhysicalNotch ? 0.14 : 0.04),
                        .init(color: NotchTheme.obsidian.opacity(0.98), location: 1.0)
                    ],
                    startPoint: .top,
                    endPoint: .bottom
                )

                // Ambient state-colored aura spilling softly from the top edge
                RadialGradient(
                    colors: [
                        activeAccent.opacity(presentation == .approval ? 0.22 : 0.12),
                        activeAccent.opacity(presentation == .approval ? 0.06 : 0.03),
                        .clear
                    ],
                    center: UnitPoint(x: 0.5, y: hasPhysicalNotch ? 0.12 : 0.0),
                    startRadius: 12,
                    endRadius: presentation == .approval ? 240 : 280
                )
            } else if presentation == .peek {
                LinearGradient(
                    colors: [
                        NotchTheme.hardwareBlack,
                        NotchTheme.void.opacity(0.94)
                    ],
                    startPoint: .top,
                    endPoint: .bottom
                )

                RadialGradient(
                    colors: [
                        activeAccent.opacity(client.orb.isActive ? 0.16 : 0.07),
                        .clear
                    ],
                    center: .bottom,
                    startRadius: 4,
                    endRadius: 140
                )
            }
        }
    }

    private var rimGradient: LinearGradient {
        let peakOpacity: Double
        switch presentation {
        case .approval:
            peakOpacity = 0.72
        case .expanded:
            peakOpacity = client.orb.isActive ? 0.46 : 0.28
        case .peek:
            peakOpacity = client.orb.isActive ? 0.52 : 0.26
        case .compact:
            peakOpacity = client.orb.isActive ? 0.36 : (hasPhysicalNotch ? 0.14 : 0.22)
        }

        if hasPhysicalNotch {
            // Transparent along y=0 so the top bezel seam completely disappears into hardware
            return LinearGradient(
                stops: [
                    .init(color: .clear, location: 0.0),
                    .init(color: activeAccent.opacity(peakOpacity * 0.25), location: 0.14),
                    .init(color: activeAccent.opacity(peakOpacity * 0.75), location: 0.55),
                    .init(color: activeAccent.opacity(peakOpacity), location: 1.0)
                ],
                startPoint: .top,
                endPoint: .bottom
            )
        } else {
            return LinearGradient(
                stops: [
                    .init(color: Color.white.opacity(peakOpacity * 0.65), location: 0.0),
                    .init(color: activeAccent.opacity(peakOpacity), location: 0.45),
                    .init(color: activeAccent.opacity(peakOpacity * 0.55), location: 1.0)
                ],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            )
        }
    }

    private var ambientGlowOpacity: Double {
        switch presentation {
        case .approval:
            return 0.34
        case .expanded:
            return client.orb.isActive ? 0.22 : 0.11
        case .peek:
            return client.orb.isActive ? 0.26 : 0.10
        case .compact:
            return client.orb.isActive ? 0.18 : 0.0
        }
    }

    // MARK: - Compact Presentation

    private var compactContent: some View {
        Group {
            if hasPhysicalNotch {
                // Subtly frames the physical camera notch with left micro-orb and right status dot
                HStack(spacing: 0) {
                    VegaOrbView(state: client.orb, size: 12)
                        .padding(.leading, topEarRadius + 1)

                    Spacer(minLength: 0)

                    statusDot(size: 5.5)
                        .padding(.trailing, topEarRadius + 3)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                // Sleek floating Dynamic Pill on non-notched displays
                HStack(spacing: 8) {
                    VegaOrbView(state: client.orb, size: 20)

                    Text("VEGA")
                        .font(.system(size: 11.5, weight: .semibold, design: .rounded))
                        .tracking(1.6)
                        .foregroundStyle(NotchTheme.textPrimary)

                    Spacer(minLength: 8)

                    statusDot(size: 6)
                }
                .padding(.horizontal, 12)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .contentShape(Rectangle())
        .onTapGesture {
            controller.toggleExpanded()
        }
    }

    // MARK: - Peek Presentation

    private var peekContent: some View {
        let leftInset = hasPhysicalNotch ? topEarRadius + 10 : 14
        let rightInset = hasPhysicalNotch ? topEarRadius + 10 : 14
        let centerGap = hasPhysicalNotch ? max(metrics.notchWidth - 18, 124) : 20

        return HStack(spacing: 0) {
            // Left wing: glowing orb + concise state label
            HStack(spacing: 7) {
                VegaOrbView(state: client.orb, size: 24)

                Text(peekStateLabel)
                    .font(.system(size: 12, weight: .semibold, design: .rounded))
                    .tracking(client.orb == .idle ? 1.1 : 0.1)
                    .foregroundStyle(peekLabelColor)
                    .lineLimit(1)
            }
            .padding(.leading, leftInset)

            // Center spacer clears the physical camera housing cleanly
            Spacer(minLength: centerGap)

            // Right wing: quick Mic + Expand buttons on hover, or live Equalizer waveform
            HStack(spacing: 6) {
                if controller.isHovering {
                    peekActionButton(
                        systemImage: client.orb == .listening ? "waveform" : "mic.fill",
                        tint: client.orb == .listening ? NotchTheme.cyan : NotchTheme.textSecondary,
                        highlighted: client.orb == .listening,
                        help: "Push to Talk"
                    ) {
                        client.pushToTalk()
                    }

                    peekActionButton(
                        systemImage: "chevron.down",
                        tint: NotchTheme.textSecondary,
                        highlighted: false,
                        help: "Expand VEGA"
                    ) {
                        controller.expand()
                    }
                } else {
                    EqualizerBarsView(state: client.orb, height: 15)
                        .padding(.trailing, 4)
                }
            }
            .padding(.trailing, rightInset)
            .animation(NotchTheme.microSpring, value: controller.isHovering)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .contentShape(Rectangle())
        .onTapGesture {
            controller.toggleExpanded()
        }
    }

    private var peekStateLabel: String {
        switch client.orb {
        case .listening: return "Listening"
        case .thinking: return "Local"
        case .deep: return "Cloud"
        case .speaking: return "Speaking"
        case .offline: return "Offline"
        case .idle: return "VEGA"
        }
    }

    private var peekLabelColor: Color {
        switch client.orb {
        case .idle:
            return NotchTheme.textPrimary
        case .offline:
            return NotchTheme.offlineSlate
        default:
            return NotchTheme.accentColor(for: client.orb)
        }
    }

    private func peekActionButton(
        systemImage: String,
        tint: Color,
        highlighted: Bool,
        help: String,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Image(systemName: systemImage)
                .font(.system(size: 10.5, weight: .semibold))
                .foregroundStyle(tint)
                .frame(width: 24, height: 24)
                .background(
                    Circle()
                        .fill(highlighted ? tint.opacity(0.22) : NotchTheme.subtleFill)
                )
                .overlay(
                    Circle()
                        .stroke(highlighted ? tint.opacity(0.55) : NotchTheme.hairline, lineWidth: 0.75)
                )
        }
        .buttonStyle(.plain)
        .help(help)
    }

    private func statusDot(size: CGFloat) -> some View {
        let dotColor: Color = {
            if !client.connected || client.orb == .offline {
                return NotchTheme.danger.opacity(0.82)
            }
            if client.orb.isActive {
                return NotchTheme.accentColor(for: client.orb)
            }
            return NotchTheme.emerald
        }()

        return Circle()
            .fill(dotColor)
            .frame(width: size, height: size)
            .shadow(color: dotColor.opacity(0.75), radius: client.orb.isActive ? 4 : 2)
    }
}
