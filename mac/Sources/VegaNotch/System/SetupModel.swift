import AppKit
import AVFoundation
import Foundation
import Observation
import ServiceManagement
import VegaNotchCore

/// Runs the first-run checklist (folder, Core, Ollama, model, voice, mic) and its one-click fixes.
@Observable
@MainActor
final class SetupModel {
    private(set) var states: [SetupItem: SetupState] = [:]
    private(set) var launchAtLogin = SMAppService.mainApp.status == .enabled

    @ObservationIgnored let supervisor: CoreSupervisor
    @ObservationIgnored private weak var client: VegaClient?
    @ObservationIgnored private var jobs: [SetupItem: Process] = [:]

    init(supervisor: CoreSupervisor, client: VegaClient) {
        self.supervisor = supervisor
        self.client = client
    }

    func state(_ item: SetupItem) -> SetupState {
        states[item] ?? .unknown
    }

    /// True when everything VEGA needs to answer typed messages is in place.
    var requiredReady: Bool {
        SetupItem.allCases.filter { !$0.isOptional }.allSatisfy { state($0).isOK }
    }

    // MARK: - Checks

    func refresh() async {
        guard let install = supervisor.install else {
            states[.install] = .missing("Choose the folder you cloned VEGA into")
            for item in SetupItem.allCases where item != .install && item != .microphone {
                states[item] = .missing("Needs the VEGA folder first")
            }
            states[.microphone] = microphoneState()
            return
        }
        states[.install] = .ok(install.root.path.replacingOccurrences(of: NSHomeDirectory(), with: "~"))
        states[.core] = coreState()

        let readable = supervisor.folderReadable  // never read the folder while macOS is asking
        let model = readable ? install.localModel : "qwen3.5:4b"
        if let tags = await ollamaTags(readable ? install : nil) {
            states[.ollama] = .ok("Running")
            if jobs[.model] == nil {
                states[.model] = SetupChecks.modelInstalled(tagsJSON: tags, model: model)
                    ? .ok(model) : .missing("\(model) isn't downloaded")
            }
        } else {
            states[.ollama] = Self.ollamaBinary() == nil
                ? .missing("Not installed. Get it from ollama.com")
                : .missing("Not running")
            states[.model] = .missing("Needs Ollama running")
        }

        if !readable {
            states[.voice] = .missing("Needs permission to read the VEGA folder")
        } else if jobs[.voice] == nil {
            states[.voice] = SetupChecks.voiceModelsPresent(in: install.kokoroDir)
                ? .ok("Whisper + Kokoro")
                : .missing("Not downloaded (~300 MB). VEGA uses the macOS voice until then")
        }
        states[.microphone] = microphoneState()
        launchAtLogin = SMAppService.mainApp.status == .enabled
    }

    private func coreState() -> SetupState {
        switch supervisor.phase {
        case .running: return .ok("Running · started by VEGA")
        case .external: return .ok("Running · started outside the app")
        case .starting: return .working("Starting…")
        case .restarting(let delay): return .working("Exited. Restarting in \(Int(delay)) s")
        case .needsAccess: return .missing("Waiting for permission to read the VEGA folder. Click Allow in "
                                           + "the macOS prompt, or turn VEGA on under Files and Folders")
        case .failed(let message): return .missing(message)
        case .idle: return client?.connected == true ? .ok("Running") : .missing("Not running")
        }
    }

    private func microphoneState() -> SetupState {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return .ok("Allowed")
        case .notDetermined: return .missing("Needed for “Hey Vega” and push-to-talk")
        default: return .missing("Blocked. Allow VEGA in System Settings")
        }
    }

    private func ollamaTags(_ install: VegaInstall?) async -> Data? {
        let host = install?.env()["OLLAMA_HOST"].flatMap { $0.isEmpty ? nil : $0 } ?? "http://localhost:11434"
        guard let url = URL(string: host)?.appendingPathComponent("api/tags") else { return nil }
        var req = URLRequest(url: url)
        req.timeoutInterval = 1.5
        guard let (data, response) = try? await URLSession.shared.data(for: req),
              (response as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return data
    }

    // MARK: - Fixes

    func chooseFolder() {
        let panel = NSOpenPanel()
        panel.title = "Choose your VEGA folder"
        panel.message = "Pick the folder you cloned VEGA into (it contains core/ and .venv/)."
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        NSApp.activate()
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let install = VegaInstall(root: url)
        guard install.isValid() else {
            states[.install] = .missing("That folder has no core/ and .venv/. Run the Quick start first")
            return
        }
        supervisor.setInstall(install)
        Task {
            await supervisor.ensureRunning()
            await refresh()
        }
    }

    func restartCore() {
        supervisor.restart()
        Task { await refresh() }
    }

    func openFolderSettings() {
        NSWorkspace.shared.open(FolderAccess.settingsURL)
    }

    func openLog() {
        guard let log = supervisor.install?.logFile else { return }
        NSWorkspace.shared.open(log)
    }

    func startOllama() {
        let app = URL(fileURLWithPath: "/Applications/Ollama.app")
        if FileManager.default.fileExists(atPath: app.path) {
            NSWorkspace.shared.openApplication(at: app, configuration: .init())
        } else if let bin = Self.ollamaBinary() {
            run(.ollama, bin, ["serve"], label: "Starting…", detached: true)
        }
        Task {
            try? await Task.sleep(for: .seconds(3))
            await refresh()
        }
    }

    func downloadModel() {
        guard let install = supervisor.install, let bin = Self.ollamaBinary() else { return }
        run(.model, bin, ["pull", install.localModel], label: "Downloading \(install.localModel)…")
    }

    func downloadVoice() {
        guard let install = supervisor.install else { return }
        run(.voice, install.python, ["-m", "vega", "voice-setup"], cwd: install.coreDir,
            label: "Downloading voice models…") { [weak self] in
            // Core loads the voice models at start-up.
            if self?.supervisor.ownsProcess == true { self?.supervisor.restart() }
        }
    }

    func requestMicrophone() {
        if AVCaptureDevice.authorizationStatus(for: .audio) == .notDetermined {
            AVCaptureDevice.requestAccess(for: .audio) { _ in
                Task { @MainActor [weak self] in await self?.refresh() }
            }
        } else if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Microphone") {
            NSWorkspace.shared.open(url)
        }
    }

    func setLaunchAtLogin(_ enabled: Bool) {
        do {
            if enabled {
                try SMAppService.mainApp.register()
            } else {
                try SMAppService.mainApp.unregister()
            }
        } catch {
            // Usually means the user must approve VEGA under Login Items.
            SMAppService.openSystemSettingsLoginItems()
        }
        launchAtLogin = SMAppService.mainApp.status == .enabled
    }

    // MARK: - Helpers

    private func run(_ item: SetupItem, _ exe: URL, _ args: [String], cwd: URL? = nil,
                     label: String, detached: Bool = false, then: (@MainActor () -> Void)? = nil) {
        guard jobs[item] == nil else { return }
        let proc = Process()
        proc.executableURL = exe
        proc.arguments = args
        proc.currentDirectoryURL = cwd
        if supervisor.folderReadable, let log = supervisor.install?.logFile,
           let handle = try? FileHandle(forWritingTo: log) {
            handle.seekToEndOfFile()
            proc.standardOutput = handle
            proc.standardError = handle
        }
        proc.terminationHandler = { p in
            let ok = p.terminationStatus == 0
            Task { @MainActor [weak self] in
                guard let self else { return }
                self.jobs[item] = nil
                if !ok { self.states[item] = .missing("Failed. See the Core log for details") }
                if ok { then?() }
                await self.refresh()
            }
        }
        do {
            try proc.run()
            states[item] = .working(label)
            // `ollama serve` keeps running; we only track jobs that finish.
            if !detached { jobs[item] = proc }
        } catch {
            states[item] = .missing("Couldn't run \(exe.lastPathComponent): \(error.localizedDescription)")
        }
    }

    static func ollamaBinary() -> URL? {
        [
            "/opt/homebrew/bin/ollama",
            "/usr/local/bin/ollama",
            "/Applications/Ollama.app/Contents/Resources/ollama",
        ]
        .map(URL.init(fileURLWithPath:))
        .first { FileManager.default.isExecutableFile(atPath: $0.path) }
    }
}
