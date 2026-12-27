import SwiftUI
import VegaNotchCore

/// First-run checklist: what VEGA needs, what's missing, and a button to fix each.
struct SetupView: View {
    @Bindable var model: SetupModel
    var onDone: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            header
            VStack(spacing: 0) {
                ForEach(SetupItem.allCases) { item in
                    row(item)
                    if item != SetupItem.allCases.last {
                        Divider().overlay(NotchTheme.hairline)
                    }
                }
            }
            .background(RoundedRectangle(cornerRadius: 12).fill(NotchTheme.subtleFill))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(NotchTheme.hairline))

            Toggle("Open VEGA at login", isOn: Binding(
                get: { model.launchAtLogin },
                set: { model.setLaunchAtLogin($0) }
            ))
            .toggleStyle(.switch)
            .foregroundStyle(NotchTheme.textSecondary)

            HStack {
                Button("Core log") { model.openLog() }
                    .disabled(model.supervisor.install == nil)
                Spacer()
                Button(model.requiredReady ? "Done" : "Close") { onDone() }
                    .keyboardShortcut(.defaultAction)
            }
        }
        .padding(24)
        .frame(width: 520)
        .background(NotchTheme.obsidian)
        .preferredColorScheme(.dark)
        .task {
            // Keep the list live while the window is open (downloads, Core start-up).
            while !Task.isCancelled {
                await model.refresh()
                try? await Task.sleep(for: .seconds(2))
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Set up VEGA")
                .font(.system(size: 20, weight: .semibold))
                .foregroundStyle(NotchTheme.textPrimary)
            Text(model.requiredReady
                 ? "All set. VEGA is ready."
                 : "A few things are needed before VEGA can answer.")
                .font(.system(size: 13))
                .foregroundStyle(NotchTheme.textMuted)
        }
    }

    private func row(_ item: SetupItem) -> some View {
        let state = model.state(item)
        return HStack(spacing: 12) {
            icon(state)
                .frame(width: 18)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(item.title)
                        .font(.system(size: 13, weight: .medium))
                        .foregroundStyle(NotchTheme.textPrimary)
                    if item.isOptional {
                        Text("optional")
                            .font(.system(size: 10))
                            .foregroundStyle(NotchTheme.textMuted)
                    }
                }
                Text(state.detail)
                    .font(.system(size: 11))
                    .foregroundStyle(NotchTheme.textMuted)
                    .lineLimit(2)
            }
            Spacer(minLength: 8)
            action(item, state)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 10)
    }

    @ViewBuilder
    private func icon(_ state: SetupState) -> some View {
        switch state {
        case .ok:
            Image(systemName: "checkmark.circle.fill").foregroundStyle(NotchTheme.emerald)
        case .missing:
            Image(systemName: "exclamationmark.circle.fill").foregroundStyle(NotchTheme.ember)
        case .working, .unknown:
            ProgressView().controlSize(.small)
        }
    }

    @ViewBuilder
    private func action(_ item: SetupItem, _ state: SetupState) -> some View {
        if case .working = state {
            EmptyView()
        } else {
            switch item {
            case .install:
                Button(state.isOK ? "Change…" : "Choose…") { model.chooseFolder() }
            case .core:
                if model.supervisor.phase == .needsAccess {
                    Button("Open Settings") { model.openFolderSettings() }
                } else if model.supervisor.install != nil, model.supervisor.phase != .external {
                    Button(state.isOK ? "Restart" : "Start") { model.restartCore() }
                }
            case .ollama:
                if !state.isOK {
                    if SetupModel.ollamaBinary() == nil {
                        Button("Get Ollama") { NSWorkspace.shared.open(URL(string: "https://ollama.com/download")!) }
                    } else {
                        Button("Start") { model.startOllama() }
                    }
                }
            case .model:
                if !state.isOK, model.state(.ollama).isOK {
                    Button("Download") { model.downloadModel() }
                }
            case .voice:
                if !state.isOK, model.supervisor.install != nil {
                    Button("Download") { model.downloadVoice() }
                }
            case .microphone:
                if !state.isOK {
                    Button("Allow") { model.requestMicrophone() }
                }
            }
        }
    }
}
