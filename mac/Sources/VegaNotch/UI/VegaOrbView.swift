import SwiftUI
import VegaNotchCore

/// Crisp 4-point VEGA celestial star silhouette with graceful concave flanks.
public struct VegaStarShape: Shape, Sendable {
    public var innerRatio: CGFloat

    public init(innerRatio: CGFloat = 0.22) {
        self.innerRatio = innerRatio
    }

    public func path(in rect: CGRect) -> Path {
        let cx = rect.midX
        let cy = rect.midY
        let rx = rect.width * 0.5
        let ry = rect.height * 0.5
        let ir = innerRatio

        var path = Path()
        // North point
        path.move(to: CGPoint(x: cx, y: cy - ry))
        // Curve to East
        path.addQuadCurve(
            to: CGPoint(x: cx + rx, y: cy),
            control: CGPoint(x: cx + rx * ir, y: cy - ry * ir)
        )
        // Curve to South
        path.addQuadCurve(
            to: CGPoint(x: cx, y: cy + ry),
            control: CGPoint(x: cx + rx * ir, y: cy + ry * ir)
        )
        // Curve to West
        path.addQuadCurve(
            to: CGPoint(x: cx - rx, y: cy),
            control: CGPoint(x: cx - rx * ir, y: cy + ry * ir)
        )
        // Curve back to North
        path.addQuadCurve(
            to: CGPoint(x: cx, y: cy - ry),
            control: CGPoint(x: cx - rx * ir, y: cy - ry * ir)
        )
        path.closeSubpath()
        return path
    }
}

/// High-craft 60/120fps celestial orb rendered via SwiftUI `Canvas` + `TimelineView`.
public struct VegaOrbView: View {
    public let state: OrbState
    public let size: CGFloat

    public init(state: OrbState, size: CGFloat = 28) {
        self.state = state
        self.size = size
    }

    public var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60.0)) { timeline in
            let t = timeline.date.timeIntervalSinceReferenceDate
            Canvas { context, canvasSize in
                drawOrb(in: &context, size: canvasSize, time: t)
            }
        }
        .frame(width: size, height: size)
        .accessibilityLabel("VEGA \(state.headline)")
    }

    private var motionProfile: (speed: Double, glow: Double, activeEnergy: Double) {
        switch state {
        case .idle:
            return (0.65, 0.72, 0.35)
        case .thinking:
            return (1.95, 0.95, 0.85)
        case .deep:
            return (2.45, 1.05, 1.0)
        case .listening:
            return (1.65, 1.0, 0.95)
        case .speaking:
            return (2.15, 1.02, 0.98)
        case .offline:
            return (0.22, 0.35, 0.12)
        }
    }

    private func drawOrb(in context: inout GraphicsContext, size: CGSize, time t: Double) {
        let center = CGPoint(x: size.width * 0.5, y: size.height * 0.5)
        let r = min(size.width, size.height) * 0.5
        guard r > 1 else { return }

        let primary = NotchTheme.accentColor(for: state)
        let secondary = NotchTheme.secondaryAccent(for: state)
        let profile = motionProfile
        let breath = 1.0 + 0.055 * sin(t * profile.speed * 1.7)

        // 1. Radial volumetric nebula glow
        let outerRadius = r * 0.98 * breath
        let outerNebula = Gradient(stops: [
            .init(color: primary.opacity(0.42 * profile.glow), location: 0.0),
            .init(color: secondary.opacity(0.24 * profile.glow), location: 0.42),
            .init(color: primary.opacity(0.06 * profile.glow), location: 0.74),
            .init(color: .clear, location: 1.0)
        ])
        context.fill(
            Path(ellipseIn: CGRect(
                x: center.x - outerRadius,
                y: center.y - outerRadius,
                width: outerRadius * 2,
                height: outerRadius * 2
            )),
            with: .radialGradient(
                outerNebula,
                center: center,
                startRadius: 0,
                endRadius: outerRadius
            )
        )

        // Inner obsidian-to-luminous volumetric sphere core
        let coreRadius = r * 0.54 * (0.96 + 0.04 * sin(t * profile.speed * 2.3 + 0.8))
        let coreGradient = Gradient(stops: [
            .init(color: Color.white.opacity(state == .offline ? 0.28 : 0.72), location: 0.0),
            .init(color: primary.opacity(0.58 * profile.glow), location: 0.36),
            .init(color: secondary.opacity(0.25 * profile.glow), location: 0.76),
            .init(color: .clear, location: 1.0)
        ])
        context.fill(
            Path(ellipseIn: CGRect(
                x: center.x - coreRadius,
                y: center.y - coreRadius,
                width: coreRadius * 2,
                height: coreRadius * 2
            )),
            with: .radialGradient(
                coreGradient,
                center: center,
                startRadius: 0,
                endRadius: coreRadius
            )
        )

        // 2. Radial acoustic frequency bars around the perimeter when listening or speaking
        if state == .listening || state == .speaking {
            drawAcousticPerimeter(
                in: &context,
                center: center,
                radius: r,
                time: t,
                primary: primary,
                secondary: secondary
            )
        }

        // 3. Dual tilted precessing elliptical gyro rings (3D orbital illusion)
        let strokeScale = max(0.75, r / 18.0)
        drawGyroRing(
            in: &context,
            center: center,
            rx: r * 0.72,
            ry: r * 0.33,
            tiltAngle: t * profile.speed * 0.72 + 0.45,
            phase: t * profile.speed * 1.1,
            lineWidth: 1.05 * strokeScale,
            color: primary,
            opacity: state == .offline ? 0.25 : 0.62
        )

        drawGyroRing(
            in: &context,
            center: center,
            rx: r * 0.67,
            ry: r * 0.27,
            tiltAngle: -t * profile.speed * 0.58 - 0.85,
            phase: -t * profile.speed * 0.9,
            lineWidth: 0.95 * strokeScale,
            color: secondary,
            opacity: state == .offline ? 0.18 : 0.50
        )

        // 4. Rotating luminous energy sweep arc + bright orbiting satellite dot
        let orbitRadius = r * 0.74
        let orbitRect = CGRect(
            x: center.x - orbitRadius,
            y: center.y - orbitRadius,
            width: orbitRadius * 2,
            height: orbitRadius * 2
        )

        // Subtle base orbital hairline
        context.stroke(
            Path(ellipseIn: orbitRect),
            with: .color(primary.opacity(state == .offline ? 0.12 : 0.18)),
            lineWidth: 0.75 * strokeScale
        )

        let headAngle = t * profile.speed * 1.65
        let sweepFraction = state.isActive ? 0.38 : 0.26
        let sweepRadians = sweepFraction * Double.pi * 2.0
        let tailAngle = headAngle - sweepRadians

        // Tapered sweep arc via conic gradient anchored to headAngle
        var arcPath = Path()
        arcPath.addArc(
            center: center,
            radius: orbitRadius,
            startAngle: .radians(tailAngle),
            endAngle: .radians(headAngle),
            clockwise: false
        )

        let sweepGradient = Gradient(stops: [
            .init(color: .clear, location: 0.0),
            .init(color: secondary.opacity(0.35 * profile.glow), location: 0.45),
            .init(color: primary.opacity(0.92), location: 0.88),
            .init(color: Color.white.opacity(0.95), location: 1.0)
        ])

        context.drawLayer { layer in
            layer.translateBy(x: center.x, y: center.y)
            layer.rotate(by: .radians(tailAngle))
            layer.translateBy(x: -center.x, y: -center.y)

            var localArc = Path()
            localArc.addArc(
                center: center,
                radius: orbitRadius,
                startAngle: .radians(0),
                endAngle: .radians(sweepRadians),
                clockwise: false
            )
            layer.stroke(
                localArc,
                with: .conicGradient(
                    sweepGradient,
                    center: center,
                    angle: .radians(0)
                ),
                style: StrokeStyle(lineWidth: 1.45 * strokeScale, lineCap: .round)
            )
        }

        // Bright orbiting satellite dot at headAngle
        if state != .offline {
            let satPos = CGPoint(
                x: center.x + cos(headAngle) * orbitRadius,
                y: center.y + sin(headAngle) * orbitRadius
            )
            let haloR = max(2.2, r * 0.16)
            let dotR = max(1.1, r * 0.068)

            context.fill(
                Path(ellipseIn: CGRect(
                    x: satPos.x - haloR,
                    y: satPos.y - haloR,
                    width: haloR * 2,
                    height: haloR * 2
                )),
                with: .radialGradient(
                    Gradient(colors: [
                        Color.white.opacity(0.85),
                        primary.opacity(0.45),
                        .clear
                    ]),
                    center: satPos,
                    startRadius: 0,
                    endRadius: haloR
                )
            )

            context.fill(
                Path(ellipseIn: CGRect(
                    x: satPos.x - dotR,
                    y: satPos.y - dotR,
                    width: dotR * 2,
                    height: dotR * 2
                )),
                with: .color(.white)
            )
        }

        // 5. Crisp VEGA 4-point star emblem at the center with starlight gradient
        let starPulse = 1.0 + (state.isActive ? 0.08 : 0.03) * sin(t * profile.speed * 2.8)
        let starRadius = r * 0.42 * starPulse
        let starRect = CGRect(
            x: center.x - starRadius,
            y: center.y - starRadius,
            width: starRadius * 2,
            height: starRadius * 2
        )
        let starPath = VegaStarShape(innerRatio: 0.21).path(in: starRect)

        // Soft bloom beneath star
        let starBloomRadius = starRadius * 1.15
        context.fill(
            Path(ellipseIn: CGRect(
                x: center.x - starBloomRadius,
                y: center.y - starBloomRadius,
                width: starBloomRadius * 2,
                height: starBloomRadius * 2
            )),
            with: .radialGradient(
                Gradient(colors: [
                    Color.white.opacity(state == .offline ? 0.16 : 0.55),
                    primary.opacity(state == .offline ? 0.08 : 0.24),
                    .clear
                ]),
                center: center,
                startRadius: 0,
                endRadius: starBloomRadius
            )
        )

        let starGradient = Gradient(stops: [
            .init(color: .white.opacity(state == .offline ? 0.55 : 1.0), location: 0.0),
            .init(color: primary.opacity(state == .offline ? 0.55 : 0.92), location: 0.72),
            .init(color: secondary.opacity(state == .offline ? 0.40 : 0.85), location: 1.0)
        ])
        context.fill(
            starPath,
            with: .linearGradient(
                starGradient,
                startPoint: CGPoint(x: starRect.minX, y: starRect.minY),
                endPoint: CGPoint(x: starRect.maxX, y: starRect.maxY)
            )
        )
    }

    private func drawGyroRing(
        in context: inout GraphicsContext,
        center: CGPoint,
        rx: CGFloat,
        ry: CGFloat,
        tiltAngle: Double,
        phase: Double,
        lineWidth: CGFloat,
        color: Color,
        opacity: Double
    ) {
        context.drawLayer { layer in
            layer.translateBy(x: center.x, y: center.y)
            layer.rotate(by: .radians(tiltAngle))

            let ellipseRect = CGRect(x: -rx, y: -ry, width: rx * 2, height: ry * 2)
            let ellipsePath = Path(ellipseIn: ellipseRect)

            // Front-to-back shading creates crisp 3D depth on the tilted orbit
            let shimmerX = cos(phase) * rx
            let shimmerY = sin(phase) * ry
            let ringGradient = Gradient(stops: [
                .init(color: Color.white.opacity(opacity * 0.95), location: 0.0),
                .init(color: color.opacity(opacity * 0.85), location: 0.35),
                .init(color: color.opacity(opacity * 0.16), location: 0.75),
                .init(color: color.opacity(opacity * 0.45), location: 1.0)
            ])

            layer.stroke(
                ellipsePath,
                with: .linearGradient(
                    ringGradient,
                    startPoint: CGPoint(x: shimmerX, y: shimmerY),
                    endPoint: CGPoint(x: -shimmerX, y: -shimmerY)
                ),
                lineWidth: lineWidth
            )
        }
    }

    private func drawAcousticPerimeter(
        in context: inout GraphicsContext,
        center: CGPoint,
        radius r: CGFloat,
        time t: Double,
        primary: Color,
        secondary: Color
    ) {
        let barCount = r < 11 ? 14 : 24
        let innerR = r * 0.80
        let maxBarLen = r * 0.19
        let barWidth = max(0.85, r * 0.048)

        for i in 0..<barCount {
            let fraction = Double(i) / Double(barCount)
            let angle = fraction * Double.pi * 2.0 + t * (state == .listening ? 0.35 : -0.45)

            // Multi-harmonic wave for organic voice cadence
            let w1 = sin(t * 7.2 + Double(i) * 0.95)
            let w2 = cos(t * 11.4 - Double(i) * 1.45)
            let w3 = sin(t * 4.3 + Double(i) * 2.1)
            let normalized = max(0.18, min(1.0, 0.46 + 0.28 * w1 + 0.18 * w2 + 0.12 * w3))

            let len = maxBarLen * normalized
            let start = CGPoint(
                x: center.x + cos(angle) * innerR,
                y: center.y + sin(angle) * innerR
            )
            let end = CGPoint(
                x: center.x + cos(angle) * (innerR + len),
                y: center.y + sin(angle) * (innerR + len)
            )

            var bar = Path()
            bar.move(to: start)
            bar.addLine(to: end)

            let barColor = (i % 2 == 0) ? primary : secondary
            context.stroke(
                bar,
                with: .color(barColor.opacity(0.45 + 0.45 * normalized)),
                style: StrokeStyle(lineWidth: barWidth, lineCap: .round)
            )
        }
    }
}

/// Sleek 5-bar animated audio waveform for peek wings & live activity feedback.
public struct EqualizerBarsView: View {
    public let state: OrbState
    public let height: CGFloat
    public let barWidth: CGFloat
    public let spacing: CGFloat

    public init(
        state: OrbState,
        height: CGFloat = 15,
        barWidth: CGFloat = 2.6,
        spacing: CGFloat = 2.4
    ) {
        self.state = state
        self.height = height
        self.barWidth = barWidth
        self.spacing = spacing
    }

    private let barCount = 5
    private var totalWidth: CGFloat {
        CGFloat(barCount) * barWidth + CGFloat(barCount - 1) * spacing
    }

    public var body: some View {
        TimelineView(.animation(minimumInterval: 1.0 / 60.0)) { timeline in
            let t = timeline.date.timeIntervalSinceReferenceDate
            Canvas { context, canvasSize in
                drawBars(in: &context, size: canvasSize, time: t)
            }
        }
        .frame(width: totalWidth, height: height)
        .accessibilityHidden(true)
    }

    private func drawBars(in context: inout GraphicsContext, size: CGSize, time t: Double) {
        let envelopes: [Double] = [0.56, 0.88, 1.0, 0.84, 0.58]
        let freqs: [Double] = [5.4, 7.6, 6.2, 8.1, 5.9]
        let phases: [Double] = [0.0, 1.3, 2.5, 0.7, 3.4]

        let topColor: Color
        let bottomColor: Color
        switch state {
        case .listening:
            topColor = NotchTheme.cyan
            bottomColor = NotchTheme.starBlue
        case .speaking:
            topColor = NotchTheme.speakingViolet
            bottomColor = NotchTheme.starBlue
        case .deep:
            topColor = NotchTheme.ember
            bottomColor = Color(hex: 0xFF7B54)
        case .thinking:
            topColor = NotchTheme.starBlue
            bottomColor = NotchTheme.cyan
        case .idle:
            topColor = NotchTheme.starBlue.opacity(0.65)
            bottomColor = NotchTheme.starBlue.opacity(0.42)
        case .offline:
            topColor = NotchTheme.offlineSlate.opacity(0.55)
            bottomColor = NotchTheme.offlineSlate.opacity(0.35)
        }

        let gradient = Gradient(colors: [topColor, bottomColor])

        for i in 0..<barCount {
            let x = CGFloat(i) * (barWidth + spacing)
            let barHeight: CGFloat

            switch state {
            case .listening, .speaking:
                let speed = state == .listening ? 1.15 : 1.0
                let w1 = 0.5 + 0.5 * sin(t * freqs[i] * speed + phases[i])
                let w2 = 0.5 + 0.5 * cos(t * (freqs[i] * 0.63) * speed - phases[i] * 1.2)
                let level = 0.22 + 0.78 * envelopes[i] * (0.62 * w1 + 0.38 * w2)
                barHeight = max(barWidth, size.height * CGFloat(level))

            case .thinking, .deep:
                let speed = state == .deep ? 1.05 : 0.85
                let wave = 0.5 + 0.5 * sin(t * 4.4 * speed - Double(i) * 0.75)
                let level = 0.24 + 0.62 * envelopes[i] * wave
                barHeight = max(barWidth, size.height * CGFloat(level))

            case .idle:
                // Subtle calm breathing micro-dots
                let breath = 0.5 + 0.5 * sin(t * 1.6 + Double(i) * 0.55)
                barHeight = barWidth + CGFloat(breath) * 1.4

            case .offline:
                barHeight = barWidth
            }

            let y = (size.height - barHeight) * 0.5
            let rect = CGRect(x: x, y: y, width: barWidth, height: barHeight)
            let capsule = Path(roundedRect: rect, cornerRadius: barWidth * 0.5)

            context.fill(
                capsule,
                with: .linearGradient(
                    gradient,
                    startPoint: CGPoint(x: rect.midX, y: rect.minY),
                    endPoint: CGPoint(x: rect.midX, y: rect.maxY)
                )
            )
        }
    }
}
