import SwiftUI
import VegaNotchCore

// MARK: - Expanded HUD View

/// Full drop-down VEGA HUD inside the expanded notch: status header, live Mac vitals,
/// streaming mini-conversation with collapsible tool chips, and Quick Ask composer.
public struct NotchExpandedView: View {
    public let client: VegaClient
    public let controller: NotchPanelController
    public let onOpenDashboard: () -> Void

    @State private var draft: String = ""
    @State private var expandedToolIDs: Set<String> = []
    @FocusState private var isComposerFocused: Bool
    @Namespace private var routeNamespace

    private let quickStarters: [(icon: String, label: String, prompt: String)] = [
        ("music.note", "Play Spotify", "Play music on Spotify"),
        ("speaker.slash", "Mute Mac", "Mute my Mac"),
        ("timer", "5m Timer", "Set a 5 minute timer for break"),
        ("sparkles", "System check", "Give me a quick status check on my Mac.")
    ]

    public init(
        client: VegaClient,
        controller: NotchPanelController,
        onOpenDashboard: @escaping () -> Void
    ) {
        self.client = client
        self.controller = controller
        self.onOpenDashboard = onOpenDashboard
    }

    private var hasPhysicalNotch: Bool { controller.metrics.hasPhysicalNotch }
    private var topPadding: CGFloat {
        hasPhysicalNotch ? max(controller.metrics.notchHeight + 2, 34) : 14
    }
    private var horizontalPadding: CGFloat {
        // Accounts for the 14pt concave ear inset on notched displays so content stays cleanly framed
        hasPhysicalNotch ? 28 : 16
    }

    private var activeModelLabel: String {
        if !client.connected {
            return "Disconnected"
        }
        let useCloud = client.orb == .deep || client.routeMode == .cloud
        if useCloud, let cloud = client.status?.cloudModel, !cloud.isEmpty {
            return compactModelName(cloud)
        }
        if let local = client.status?.localModel, !local.isEmpty {
            return compactModelName(local)
        }
        return "VEGA Core"
    }

    private var recentMessages: [ChatMessage] {
        Array(client.messages.suffix(6))
    }

    public var body: some View {
        VStack(spacing: 0) {
            headerBar
                .padding(.top, topPadding)
                .padding(.horizontal, horizontalPadding)
                .padding(.bottom, 8)

            if let vitals = client.vitals {
                vitalsStrip(vitals)
                    .padding(.horizontal, horizontalPadding)
                    .padding(.bottom, 7)
            }

            mediaControlStrip
                .padding(.horizontal, horizontalPadding)
                .padding(.bottom, 8)

            Rectangle()
                .fill(NotchTheme.hairline)
                .frame(height: 0.5)
                .padding(.horizontal, horizontalPadding)

            conversationStream
                .frame(maxWidth: .infinity, maxHeight: .infinity)

            Rectangle()
                .fill(NotchTheme.hairline)
                .frame(height: 0.5)
                .padding(.horizontal, horizontalPadding)

            composerArea
                .padding(.horizontal, horizontalPadding)
                .padding(.top, 9)
                .padding(.bottom, 13)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .onAppear {
            Task { @MainActor in
                try? await Task.sleep(for: .milliseconds(80))
                isComposerFocused = true
            }
        }
    }

    // MARK: - Top Header Bar

    private var headerBar: some View {
        HStack(spacing: 10) {
            VegaOrbView(state: client.orb, size: 36)

            VStack(alignment: .leading, spacing: 3) {
                Text(client.orb.headline)
                    .font(.system(size: 13.5, weight: .semibold, design: .rounded))
                    .foregroundStyle(NotchTheme.textPrimary)
                    .lineLimit(1)

                HStack(spacing: 5) {
                    Circle()
                        .fill(modelDotColor)
                        .frame(width: 5.5, height: 5.5)

                    Text(activeModelLabel)
                        .font(.system(size: 10.5, weight: .medium, design: .monospaced))
                        .foregroundStyle(NotchTheme.textSecondary)
                        .lineLimit(1)
                }
                .padding(.horizontal, 7)
                .padding(.vertical, 2)
                .background(
                    Capsule()
                        .fill(NotchTheme.subtleFill)
                )
                .overlay(
                    Capsule()
                        .stroke(NotchTheme.hairline, lineWidth: 0.6)
                )
            }

            Spacer(minLength: 6)

            HStack(spacing: 5) {
                if client.orb == .speaking {
                    headerIconButton(
                        systemImage: "speaker.slash.fill",
                        tint: NotchTheme.danger,
                        active: true,
                        help: "Stop Speaking"
                    ) {
                        client.stopSpeaking()
                    }
                    .transition(.scale.combined(with: .opacity))
                }

                let wakeOn = client.voice?.wake ?? false
                headerIconButton(
                    systemImage: wakeOn ? "ear.badge.waveform" : "ear",
                    tint: wakeOn ? NotchTheme.cyan : NotchTheme.textSecondary,
                    active: wakeOn,
                    help: wakeOn ? "\"Hey Vega\" Wake Word: On" : "\"Hey Vega\" Wake Word: Off"
                ) {
                    client.toggleWake()
                }

                headerIconButton(
                    systemImage: "macwindow",
                    tint: NotchTheme.textSecondary,
                    active: false,
                    help: "Open VEGA Dashboard"
                ) {
                    onOpenDashboard()
                }

                headerIconButton(
                    systemImage: "chevron.up",
                    tint: NotchTheme.textSecondary,
                    active: false,
                    help: "Collapse (Esc)"
                ) {
                    controller.collapse()
                }
                .keyboardShortcut(.escape, modifiers: [])
            }
        }
    }

    private var modelDotColor: Color {
        if !client.connected { return NotchTheme.danger }
        if client.orb == .deep || client.routeMode == .cloud { return NotchTheme.ember }
        return NotchTheme.starBlue
    }

    private func headerIconButton(
        systemImage: String,
        tint: Color,
        active: Bool,
        help: String,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Image(systemName: systemImage)
                .font(.system(size: 11, weight: .semibold))
                .foregroundStyle(tint)
                .frame(width: 26, height: 26)
                .background(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(active ? tint.opacity(0.18) : NotchTheme.subtleFill)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .stroke(active ? tint.opacity(0.45) : NotchTheme.hairline, lineWidth: 0.7)
                )
        }
        .buttonStyle(.plain)
        .help(help)
    }

    // MARK: - Live Mac Vitals Micro-Strip

    private var mediaControlStrip: some View {
        let spotify = client.media?.spotify
        let audio = client.media?.audio
        let muted = audio?.muted ?? false
        let isPlaying = spotify?.playing ?? false
        let hasTrack = !(spotify?.track.isEmpty ?? true)
        let activeTimer = client.media?.timers.first

        return HStack(spacing: 8) {
            // Now playing pill + transport controls
            HStack(spacing: 6) {
                Image(systemName: isPlaying ? "music.note" : "music.note.list")
                    .font(.system(size: 10, weight: .semibold))
                    .foregroundStyle(isPlaying ? NotchTheme.emerald : NotchTheme.textMuted)

                Text(hasTrack ? "\(spotify!.track) · \(spotify!.artist)" : "Spotify")
                    .font(.system(size: 10.5, weight: .medium, design: .rounded))
                    .foregroundStyle(hasTrack ? NotchTheme.textPrimary : NotchTheme.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.tail)

                Spacer(minLength: 4)

                HStack(spacing: 3) {
                    miniMediaButton("backward.fill", help: "Previous track") {
                        client.spotifyAction("previous")
                    }
                    miniMediaButton(isPlaying ? "pause.fill" : "play.fill", tint: isPlaying ? NotchTheme.emerald : NotchTheme.starBlue, help: isPlaying ? "Pause Spotify" : "Play Spotify") {
                        client.spotifyAction("toggle")
                    }
                    miniMediaButton("forward.fill", help: "Next track") {
                        client.spotifyAction("next")
                    }
                }
            }
            .padding(.horizontal, 9)
            .padding(.vertical, 5)
            .background(
                RoundedRectangle(cornerRadius: 9, style: .continuous)
                    .fill(NotchTheme.subtleFill)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 9, style: .continuous)
                    .stroke(isPlaying ? NotchTheme.emerald.opacity(0.32) : NotchTheme.hairline, lineWidth: 0.65)
            )

            // Active timer pill (when any timer is running)
            if let timer = activeTimer {
                HStack(spacing: 4) {
                    Image(systemName: "timer")
                        .font(.system(size: 9.5, weight: .semibold))
                    Text("\(timer.remainingSeconds / 60):\(String(format: "%02d", timer.remainingSeconds % 60))")
                        .font(.system(size: 10, weight: .semibold, design: .monospaced))
                }
                .foregroundStyle(NotchTheme.ember)
                .padding(.horizontal, 8)
                .padding(.vertical, 5)
                .background(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .fill(NotchTheme.ember.opacity(0.14))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .stroke(NotchTheme.ember.opacity(0.35), lineWidth: 0.65)
                )
            }

            // 1-tap Mute / Unmute toggle pill
            Button {
                client.toggleMute()
            } label: {
                HStack(spacing: 4) {
                    Image(systemName: muted ? "speaker.slash.fill" : "speaker.wave.2.fill")
                        .font(.system(size: 10, weight: .semibold))
                    Text(muted ? "Muted" : "\(audio?.volume ?? 50)%")
                        .font(.system(size: 10, weight: .semibold, design: .monospaced))
                }
                .foregroundStyle(muted ? NotchTheme.danger : NotchTheme.starBlue)
                .padding(.horizontal, 8)
                .padding(.vertical, 5)
                .background(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .fill((muted ? NotchTheme.danger : NotchTheme.starBlue).opacity(0.14))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 9, style: .continuous)
                        .stroke((muted ? NotchTheme.danger : NotchTheme.starBlue).opacity(0.35), lineWidth: 0.65)
                )
            }
            .buttonStyle(.plain)
            .help(muted ? "Unmute Mac" : "Mute Mac")
        }
    }

    private func miniMediaButton(
        _ systemImage: String,
        tint: Color = NotchTheme.textSecondary,
        help: String,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Image(systemName: systemImage)
                .font(.system(size: 9.5, weight: .semibold))
                .foregroundStyle(tint)
                .frame(width: 20, height: 18)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(help)
    }

    private func vitalsStrip(_ vitals: SystemVitals) -> some View {
        HStack(spacing: 8) {
            HStack(spacing: 6) {
                Text("CPU \(Int(vitals.cpu.rounded()))%")
                    .foregroundStyle(vitals.cpu > 80 ? NotchTheme.ember : NotchTheme.textSecondary)

                Text("·")
                    .foregroundStyle(NotchTheme.textMuted.opacity(0.6))

                Text("RAM \(String(format: "%.1f", vitals.memoryGBUsed))/\(Int(vitals.memoryGBTotal.rounded()))G")
                    .foregroundStyle(NotchTheme.textSecondary)

                if let battery = vitals.battery {
                    Text("·")
                        .foregroundStyle(NotchTheme.textMuted.opacity(0.6))

                    HStack(spacing: 3) {
                        Text(battery.plugged ? "⚡" : "🔋")
                            .font(.system(size: 9.5))
                        Text("\(Int(battery.percent.rounded()))%")
                            .foregroundStyle(
                                battery.percent < 20 && !battery.plugged
                                    ? NotchTheme.danger
                                    : (battery.plugged ? NotchTheme.emerald : NotchTheme.textSecondary)
                            )
                    }
                }
            }
            .font(.system(size: 10.5, weight: .medium, design: .monospaced))
            .monospacedDigit()

            Spacer(minLength: 4)

            if !client.messages.isEmpty {
                Button {
                    client.clearMessages()
                } label: {
                    Text("Clear")
                        .font(.system(size: 10, weight: .medium, design: .rounded))
                        .foregroundStyle(NotchTheme.textMuted)
                }
                .buttonStyle(.plain)
                .help("Clear Conversation")
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(
            RoundedRectangle(cornerRadius: 9, style: .continuous)
                .fill(NotchTheme.void.opacity(0.68))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 9, style: .continuous)
                .stroke(NotchTheme.hairline, lineWidth: 0.6)
        )
    }

    // MARK: - Live Conversation Mini-Stream

    private var conversationStream: some View {
        Group {
            if recentMessages.isEmpty {
                emptyWelcomeState
            } else {
                ScrollViewReader { proxy in
                    ScrollView(.vertical, showsIndicators: false) {
                        LazyVStack(alignment: .leading, spacing: 9) {
                            ForEach(recentMessages) { message in
                                messageRow(message)
                                    .id(message.id)
                            }
                            Color.clear
                                .frame(height: 1)
                                .id("stream-bottom")
                        }
                        .padding(.horizontal, horizontalPadding)
                        .padding(.vertical, 10)
                    }
                    .onAppear {
                        proxy.scrollTo("stream-bottom", anchor: .bottom)
                    }
                    .onChange(of: client.messages.count) { _, _ in
                        withAnimation(NotchTheme.snappySpring) {
                            proxy.scrollTo("stream-bottom", anchor: .bottom)
                        }
                    }
                    .onChange(of: client.latestAssistantMessage?.text.count) { _, _ in
                        proxy.scrollTo("stream-bottom", anchor: .bottom)
                    }
                }
            }
        }
    }

    private var emptyWelcomeState: some View {
        VStack(alignment: .leading, spacing: 10) {
            Spacer(minLength: 4)

            VStack(alignment: .leading, spacing: 3) {
                let greetingName = client.status?.userName.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                Text(greetingName.isEmpty ? "VEGA is standing by." : "Standing by, \(greetingName).")
                    .font(.system(size: 13, weight: .semibold, design: .rounded))
                    .foregroundStyle(NotchTheme.textPrimary)

                Text("Ask anything, switch brain routes, or tap the mic to speak.")
                    .font(.system(size: 11.5))
                    .foregroundStyle(NotchTheme.textMuted)
            }

            LazyVGrid(columns: [GridItem(.flexible(), spacing: 7), GridItem(.flexible(), spacing: 7)], spacing: 7) {
                ForEach(quickStarters, id: \.label) { starter in
                    Button {
                        client.send(starter.prompt)
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: starter.icon)
                                .font(.system(size: 10.5, weight: .semibold))
                                .foregroundStyle(NotchTheme.starBlue)

                            Text(starter.label)
                                .font(.system(size: 11.5, weight: .medium, design: .rounded))
                                .foregroundStyle(NotchTheme.textSecondary)
                                .lineLimit(1)

                            Spacer(minLength: 0)
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 7)
                        .background(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .fill(NotchTheme.subtleFill)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 10, style: .continuous)
                                .stroke(NotchTheme.hairline, lineWidth: 0.7)
                        )
                    }
                    .buttonStyle(.plain)
                }
            }

            Spacer(minLength: 4)
        }
        .padding(.horizontal, horizontalPadding)
    }

    @ViewBuilder
    private func messageRow(_ message: ChatMessage) -> some View {
        if message.role == .user {
            HStack {
                Spacer(minLength: 42)
                Text(message.text)
                    .font(.system(size: 12.5))
                    .foregroundStyle(NotchTheme.textPrimary)
                    .textSelection(.enabled)
                    .padding(.horizontal, 11)
                    .padding(.vertical, 7)
                    .background(
                        RoundedRectangle(cornerRadius: 13, style: .continuous)
                            .fill(NotchTheme.starBlue.opacity(0.15))
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: 13, style: .continuous)
                            .stroke(NotchTheme.starBlue.opacity(0.28), lineWidth: 0.7)
                    )
            }
        } else {
            VStack(alignment: .leading, spacing: 5) {
                // VEGA star badge + route tag + streaming indicator
                HStack(spacing: 5) {
                    VegaStarShape(innerRatio: 0.22)
                        .fill(
                            LinearGradient(
                                colors: [.white, routeAccent(for: message.route)],
                                startPoint: .topLeading,
                                endPoint: .bottomTrailing
                            )
                        )
                        .frame(width: 11, height: 11)

                    Text("VEGA")
                        .font(.system(size: 10, weight: .bold, design: .rounded))
                        .tracking(1.0)
                        .foregroundStyle(NotchTheme.textSecondary)

                    if let route = message.route {
                        let tagColor = route == .cloud ? NotchTheme.ember : NotchTheme.starBlue
                        Text(route == .cloud ? "Cloud" : "Local")
                            .font(.system(size: 9.5, weight: .semibold, design: .rounded))
                            .foregroundStyle(tagColor)
                            .padding(.horizontal, 5.5)
                            .padding(.vertical, 1.5)
                            .background(
                                Capsule()
                                    .fill(tagColor.opacity(0.14))
                            )
                    }

                    if message.streaming {
                        ProgressView()
                            .controlSize(.mini)
                            .scaleEffect(0.65)
                            .tint(NotchTheme.starBlue)
                    }
                }

                // Compact collapsible tool chips
                if !message.tools.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 5) {
                                ForEach(message.tools) { tool in
                                    toolChip(tool)
                                }
                            }
                        }

                        ForEach(message.tools.filter { expandedToolIDs.contains($0.id) }) { tool in
                            VStack(alignment: .leading, spacing: 2) {
                                if !tool.argsSummary.isEmpty {
                                    Text(tool.argsSummary)
                                        .font(.system(size: 10, design: .monospaced))
                                        .foregroundStyle(NotchTheme.textSecondary)
                                        .lineLimit(2)
                                }
                                if let result = tool.result, !result.isEmpty {
                                    Text(result)
                                        .font(.system(size: 10, design: .monospaced))
                                        .foregroundStyle(NotchTheme.textMuted)
                                        .lineLimit(3)
                                }
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 5)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(
                                RoundedRectangle(cornerRadius: 7, style: .continuous)
                                    .fill(NotchTheme.void.opacity(0.85))
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: 7, style: .continuous)
                                    .stroke(NotchTheme.hairline, lineWidth: 0.6)
                            )
                        }
                    }
                }

                // Reply text
                let displayText = message.text.trimmingCharacters(in: .whitespacesAndNewlines)
                if !displayText.isEmpty {
                    Text(displayText)
                        .font(.system(size: 12.5))
                        .foregroundStyle(NotchTheme.textPrimary.opacity(0.95))
                        .lineSpacing(2)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                } else if message.streaming {
                    Text("Formulating response…")
                        .font(.system(size: 12))
                        .italic()
                        .foregroundStyle(NotchTheme.textMuted)
                }

                // Inline errors if any
                if !message.errors.isEmpty {
                    ForEach(message.errors, id: \.self) { err in
                        Text(err)
                            .font(.system(size: 11, weight: .medium))
                            .foregroundStyle(NotchTheme.danger)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(
                                RoundedRectangle(cornerRadius: 7, style: .continuous)
                                    .fill(NotchTheme.danger.opacity(0.12))
                            )
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.trailing, 18)
        }
    }

    private func toolChip(_ tool: ToolStep) -> some View {
        let isExpanded = expandedToolIDs.contains(tool.id)
        let accent = tool.isDone ? NotchTheme.emerald : NotchTheme.cyan

        return Button {
            withAnimation(NotchTheme.microSpring) {
                if isExpanded {
                    expandedToolIDs.remove(tool.id)
                } else {
                    expandedToolIDs.insert(tool.id)
                }
            }
        } label: {
            HStack(spacing: 4) {
                Image(systemName: tool.isDone ? "checkmark.circle.fill" : "bolt.circle.fill")
                    .font(.system(size: 9.5))
                    .foregroundStyle(accent)

                Text(tool.displayName)
                    .font(.system(size: 10, weight: .medium, design: .monospaced))
                    .foregroundStyle(NotchTheme.textSecondary)
                    .lineLimit(1)

                Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                    .font(.system(size: 8, weight: .semibold))
                    .foregroundStyle(NotchTheme.textMuted)
            }
            .padding(.horizontal, 7)
            .padding(.vertical, 3.5)
            .background(
                Capsule()
                    .fill(NotchTheme.surface.opacity(0.85))
            )
            .overlay(
                Capsule()
                    .stroke(accent.opacity(isExpanded ? 0.5 : 0.25), lineWidth: 0.65)
            )
        }
        .buttonStyle(.plain)
    }

    private func routeAccent(for route: VegaRoute?) -> Color {
        switch route {
        case .cloud: return NotchTheme.ember
        case .local: return NotchTheme.starBlue
        case nil: return NotchTheme.accentColor(for: client.orb)
        }
    }

    // MARK: - Quick Ask Composer

    private var composerArea: some View {
        VStack(spacing: 7) {
            // Input field + Mic + Send
            HStack(spacing: 7) {
                TextField("Ask VEGA anything…", text: $draft)
                    .textFieldStyle(.plain)
                    .font(.system(size: 13))
                    .foregroundStyle(NotchTheme.textPrimary)
                    .focused($isComposerFocused)
                    .onSubmit {
                        submitDraft()
                    }

                // Push-to-Talk Mic button (glows cyan when listening)
                let isListening = client.orb == .listening
                Button {
                    client.pushToTalk()
                } label: {
                    Image(systemName: isListening ? "waveform" : "mic.fill")
                        .font(.system(size: 11.5, weight: .semibold))
                        .foregroundStyle(isListening ? NotchTheme.void : NotchTheme.textSecondary)
                        .frame(width: 26, height: 26)
                        .background(
                            Circle()
                                .fill(isListening ? NotchTheme.cyan : NotchTheme.subtleFill)
                        )
                        .overlay(
                            Circle()
                                .stroke(isListening ? NotchTheme.cyan : NotchTheme.hairline, lineWidth: 0.75)
                        )
                        .shadow(color: isListening ? NotchTheme.cyan.opacity(0.65) : .clear, radius: 7)
                }
                .buttonStyle(.plain)
                .help("Push to Talk")

                // Send arrow button
                let canSend = !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                Button {
                    submitDraft()
                } label: {
                    Image(systemName: "arrow.up")
                        .font(.system(size: 11.5, weight: .bold))
                        .foregroundStyle(canSend ? NotchTheme.void : NotchTheme.textMuted)
                        .frame(width: 26, height: 26)
                        .background(
                            Circle()
                                .fill(canSend ? NotchTheme.starBlue : NotchTheme.subtleFill)
                        )
                }
                .buttonStyle(.plain)
                .disabled(!canSend)
                .help("Send Message")
            }
            .padding(.leading, 12)
            .padding(.trailing, 5)
            .padding(.vertical, 5)
            .background(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .fill(NotchTheme.void.opacity(0.9))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 13, style: .continuous)
                    .stroke(
                        isComposerFocused ? NotchTheme.starBlue.opacity(0.45) : NotchTheme.hairline,
                        lineWidth: 0.9
                    )
            )

            // Bottom control bar: Segmented Brain Mode pill + subtle hints
            HStack(spacing: 8) {
                brainModeSegmentedPill

                Spacer(minLength: 4)

                Text("↩ Send  ·  Esc Hide")
                    .font(.system(size: 10, weight: .medium, design: .rounded))
                    .foregroundStyle(NotchTheme.textMuted.opacity(0.85))
            }
        }
    }

    private var brainModeSegmentedPill: some View {
        HStack(spacing: 2) {
            ForEach(RouteMode.allCases, id: \.self) { mode in
                let isSelected = client.routeMode == mode
                let modeColor: Color = {
                    switch mode {
                    case .auto: return NotchTheme.starBlue
                    case .local: return NotchTheme.cyan
                    case .cloud: return NotchTheme.ember
                    }
                }()

                Button {
                    withAnimation(NotchTheme.snappySpring) {
                        client.routeMode = mode
                    }
                } label: {
                    Text(mode.label)
                        .font(.system(size: 10.5, weight: isSelected ? .semibold : .medium, design: .rounded))
                        .foregroundStyle(isSelected ? modeColor : NotchTheme.textMuted)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 3.5)
                        .background {
                            if isSelected {
                                Capsule()
                                    .fill(modeColor.opacity(0.16))
                                    .overlay(
                                        Capsule()
                                            .stroke(modeColor.opacity(0.4), lineWidth: 0.65)
                                    )
                                    .matchedGeometryEffect(id: "route-pill", in: routeNamespace)
                            }
                        }
                }
                .buttonStyle(.plain)
            }
        }
        .padding(2)
        .background(
            Capsule()
                .fill(NotchTheme.void.opacity(0.85))
        )
        .overlay(
            Capsule()
                .stroke(NotchTheme.hairline, lineWidth: 0.65)
        )
    }

    private func submitDraft() {
        let trimmed = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return }
        client.send(trimmed)
        draft = ""
    }

    private func compactModelName(_ raw: String) -> String {
        if let slash = raw.lastIndex(of: "/") {
            return String(raw[raw.index(after: slash)...])
        }
        return raw
    }
}

// MARK: - Priority Shell Approval View

/// High-contrast warm-ember approval pop-down rendered directly out of the notch
/// when VEGA requests shell command execution approval.
public struct NotchApprovalView: View {
    public let approval: ApprovalRequest
    public let client: VegaClient
    public let controller: NotchPanelController

    public init(
        approval: ApprovalRequest,
        client: VegaClient,
        controller: NotchPanelController
    ) {
        self.approval = approval
        self.client = client
        self.controller = controller
    }

    private var hasPhysicalNotch: Bool { controller.metrics.hasPhysicalNotch }
    private var topPadding: CGFloat {
        hasPhysicalNotch ? max(controller.metrics.notchHeight + 2, 34) : 14
    }
    private var horizontalPadding: CGFloat {
        hasPhysicalNotch ? 28 : 16
    }

    public var body: some View {
        TimelineView(.periodic(from: .now, by: 0.25)) { timeline in
            let remaining = approval.remainingSeconds(at: timeline.date)
            let progress = approval.progress(at: timeline.date)

            VStack(alignment: .leading, spacing: 10) {
                // Amber warning header + live countdown
                HStack(spacing: 8) {
                    ZStack {
                        Circle()
                            .fill(NotchTheme.ember.opacity(0.2))
                            .frame(width: 24, height: 24)
                        Image(systemName: "exclamationmark.shield.fill")
                            .font(.system(size: 12, weight: .semibold))
                            .foregroundStyle(NotchTheme.ember)
                    }

                    VStack(alignment: .leading, spacing: 1) {
                        HStack(spacing: 5) {
                            Text("Approval required")
                                .font(.system(size: 12.5, weight: .bold, design: .rounded))
                                .foregroundStyle(NotchTheme.ember)

                            Text("·")
                                .foregroundStyle(NotchTheme.textMuted)

                            Text(approval.label.isEmpty ? "Shell command" : approval.label)
                                .font(.system(size: 12, weight: .medium, design: .rounded))
                                .foregroundStyle(NotchTheme.textSecondary)
                                .lineLimit(1)
                        }

                        if !approval.detail.isEmpty, approval.detail != approval.command {
                            Text(approval.detail)
                                .font(.system(size: 10.5))
                                .foregroundStyle(NotchTheme.textMuted)
                                .lineLimit(1)
                        }
                    }

                    Spacer(minLength: 6)

                    // Live countdown pill
                    Text("\(remaining)s")
                        .font(.system(size: 11, weight: .semibold, design: .monospaced))
                        .monospacedDigit()
                        .foregroundStyle(remaining <= 15 ? NotchTheme.danger : NotchTheme.ember)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(
                            Capsule()
                                .fill((remaining <= 15 ? NotchTheme.danger : NotchTheme.ember).opacity(0.15))
                        )
                        .overlay(
                            Capsule()
                                .stroke((remaining <= 15 ? NotchTheme.danger : NotchTheme.ember).opacity(0.35), lineWidth: 0.7)
                        )
                }

                // Shrinking amber progress bar
                GeometryReader { geo in
                    ZStack(alignment: .leading) {
                        Capsule()
                            .fill(Color.white.opacity(0.08))

                        Capsule()
                            .fill(
                                LinearGradient(
                                    colors: [
                                        remaining <= 15 ? NotchTheme.danger : NotchTheme.ember,
                                        Color(hex: 0xFFE29F)
                                    ],
                                    startPoint: .leading,
                                    endPoint: .trailing
                                )
                            )
                            .frame(width: max(0, geo.size.width * progress))
                            .shadow(color: NotchTheme.ember.opacity(0.55), radius: 4)
                    }
                }
                .frame(height: 3.5)

                // Monospace terminal command well
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        Text("$")
                            .font(.system(size: 12, weight: .bold, design: .monospaced))
                            .foregroundStyle(NotchTheme.ember)

                        Text(approval.command)
                            .font(.system(size: 12, weight: .medium, design: .monospaced))
                            .foregroundStyle(NotchTheme.textPrimary)
                            .textSelection(.enabled)
                    }
                    .padding(.horizontal, 11)
                    .padding(.vertical, 9)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .fill(NotchTheme.void.opacity(0.95))
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 10, style: .continuous)
                        .stroke(NotchTheme.ember.opacity(0.28), lineWidth: 0.85)
                )

                // Prominent Deny (Esc) & Allow (⌘↩) action buttons
                HStack(spacing: 9) {
                    Button {
                        client.answerApproval(id: approval.id, approved: false)
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "xmark")
                                .font(.system(size: 11, weight: .bold))
                            Text("Deny")
                                .font(.system(size: 12.5, weight: .semibold, design: .rounded))
                            Text("Esc")
                                .font(.system(size: 10, weight: .medium, design: .monospaced))
                                .foregroundStyle(NotchTheme.danger.opacity(0.8))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1.5)
                                .background(
                                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                                        .fill(NotchTheme.danger.opacity(0.14))
                                )
                        }
                        .foregroundStyle(NotchTheme.danger)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 8)
                        .background(
                            RoundedRectangle(cornerRadius: 11, style: .continuous)
                                .fill(NotchTheme.danger.opacity(0.12))
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 11, style: .continuous)
                                .stroke(NotchTheme.danger.opacity(0.32), lineWidth: 0.85)
                        )
                    }
                    .buttonStyle(.plain)
                    .keyboardShortcut(.escape, modifiers: [])

                    Button {
                        client.answerApproval(id: approval.id, approved: true)
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: "checkmark")
                                .font(.system(size: 11, weight: .bold))
                            Text("Allow")
                                .font(.system(size: 12.5, weight: .bold, design: .rounded))
                            Text("⌘↩")
                                .font(.system(size: 10, weight: .semibold, design: .monospaced))
                                .foregroundStyle(NotchTheme.void.opacity(0.75))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1.5)
                                .background(
                                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                                        .fill(NotchTheme.void.opacity(0.16))
                                )
                        }
                        .foregroundStyle(NotchTheme.void)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 8)
                        .background(
                            RoundedRectangle(cornerRadius: 11, style: .continuous)
                                .fill(
                                    LinearGradient(
                                        colors: [NotchTheme.ember, Color(hex: 0xFFD08A)],
                                        startPoint: .topLeading,
                                        endPoint: .bottomTrailing
                                    )
                                )
                        )
                        .shadow(color: NotchTheme.ember.opacity(0.35), radius: 8, y: 2)
                    }
                    .buttonStyle(.plain)
                    .keyboardShortcut(.return, modifiers: .command)
                }
            }
            .padding(.top, topPadding)
            .padding(.horizontal, horizontalPadding)
            .padding(.bottom, 13)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        }
    }
}
