import Foundation
import Observation
import VegaNotchCore

/// Runs VEGA Core as a child of VEGA.app, so it starts with the app, restarts
/// after a crash and stops on quit.
///
/// Running Core as our child (rather than a bare launchd job) makes macOS
/// attribute its microphone, screen and automation access to VEGA.app, so the
/// permission prompts name VEGA and are granted once.
@Observable
@MainActor
final class CoreSupervisor {
    enum Phase: Equatable {
        case idle
        case external      // Core was already running (e.g. from a terminal)
        case starting
        case running
        case restarting(Double)
        case needsAccess   // waiting for the user to let VEGA read its folder (e.g. in ~/Documents)
        case failed(String)
    }

    private(set) var phase: Phase = .idle
    private(set) var install: VegaInstall?
    /// VEGA may read its folder. Until then nothing touches it on the main thread: in a
    /// protected folder like ~/Documents, the first read waits on a macOS prompt.
    private(set) var folderReadable = false

    @ObservationIgnored private let baseURL: URL
    @ObservationIgnored private var process: Process?
    @ObservationIgnored private var stopping = false
    @ObservationIgnored private var quickCrashes = 0
    @ObservationIgnored private var startedAt = Date.distantPast
    @ObservationIgnored private var restartTask: Task<Void, Never>?
    @ObservationIgnored private var launchTask: Task<Void, Never>?

    init(baseURL: URL) {
        self.baseURL = baseURL
        self.install = VegaInstall.locate()
    }

    var ownsProcess: Bool { process?.isRunning == true }

    func setInstall(_ install: VegaInstall) {
        UserDefaults.standard.set(install.root.path, forKey: VegaInstall.defaultsKey)
        self.install = install
        folderReadable = false
    }

    /// Start Core unless something is already answering on the Core port.
    func ensureRunning() async {
        guard !ownsProcess else { return }
        if await Self.isReachable(baseURL) {
            phase = .external
            return
        }
        launch()
    }

    func restart() {
        restartTask?.cancel()
        launchTask?.cancel()
        if let process, process.isRunning {
            stopping = true
            process.terminationHandler = nil
            process.terminate()
            process.waitUntilExit()
            stopping = false
        }
        process = nil
        quickCrashes = 0
        launch()
    }

    func stop() {
        stopping = true
        restartTask?.cancel()
        launchTask?.cancel()
        guard let process, process.isRunning else { return }
        process.terminate()
        // Give uvicorn a moment to shut down cleanly before the app exits.
        let deadline = Date().addingTimeInterval(3)
        while process.isRunning && Date() < deadline {
            Thread.sleep(forTimeInterval: 0.05)
        }
        if process.isRunning {
            kill(process.processIdentifier, SIGKILL)
        }
    }

    private func launch() {
        guard let install else {
            phase = .failed("VEGA folder not found")
            return
        }
        guard folderReadable else {
            phase = .starting
            launchTask = Task { [weak self] in await self?.awaitFolderAccess(install) }
            return
        }
        let fm = FileManager.default
        try? fm.createDirectory(at: install.logFile.deletingLastPathComponent(), withIntermediateDirectories: true)
        if !fm.fileExists(atPath: install.logFile.path) {
            fm.createFile(atPath: install.logFile.path, contents: nil)
        }

        let proc = Process()
        proc.executableURL = install.python
        proc.arguments = ["-m", "vega"]
        proc.currentDirectoryURL = install.coreDir
        proc.environment = Self.childEnvironment()
        if let log = try? FileHandle(forWritingTo: install.logFile) {
            log.seekToEndOfFile()
            proc.standardOutput = log
            proc.standardError = log
        }
        proc.terminationHandler = { [weak self] p in
            let status = p.terminationStatus
            Task { @MainActor [weak self] in
                self?.handleExit(status: status)
            }
        }

        do {
            phase = .starting
            startedAt = Date()
            try proc.run()
            process = proc
            Task { [weak self] in await self?.awaitReady() }
        } catch {
            phase = .failed("Couldn't start Core: \(error.localizedDescription)")
        }
    }

    /// Read a file in the VEGA folder off the main thread, then launch. If macOS is asking
    /// the user first, say so instead of freezing the app while the prompt is up.
    private func awaitFolderAccess(_ install: VegaInstall) async {
        let probe = install.coreDir.appendingPathComponent("vega/__main__.py")
        let slow = Task { [weak self] in
            try? await Task.sleep(for: .seconds(1.5))
            if !Task.isCancelled { self?.phase = .needsAccess }
        }
        let access = await FolderAccess.check(probe)
        slow.cancel()
        guard !Task.isCancelled, install == self.install else { return }
        if access == .denied {
            phase = .failed("VEGA isn't allowed to read \(install.root.lastPathComponent). Turn it on in "
                            + "System Settings › Privacy & Security › Files and Folders")
            return
        }
        folderReadable = true
        launch()
    }

    private func awaitReady() async {
        for _ in 0..<120 {
            guard ownsProcess else { return }
            if await Self.isReachable(baseURL) {
                phase = .running
                return
            }
            try? await Task.sleep(for: .milliseconds(500))
        }
    }

    private func handleExit(status: Int32) {
        process = nil
        guard !stopping else {
            phase = .idle
            return
        }
        // A run that lasted a minute wasn't a crash loop; start the backoff over.
        quickCrashes = Date().timeIntervalSince(startedAt) > 60 ? 1 : quickCrashes + 1
        let delay = SetupChecks.restartDelay(afterCrashes: quickCrashes)
        phase = .restarting(delay)
        restartTask = Task { [weak self] in
            try? await Task.sleep(for: .seconds(delay))
            guard !Task.isCancelled else { return }
            await self?.ensureRunning()
        }
    }

    /// Apps launched from Finder get a bare PATH; add Homebrew so Core's tools find ollama, git, etc.
    private static func childEnvironment() -> [String: String] {
        var env = ProcessInfo.processInfo.environment
        let extra = ["/opt/homebrew/bin", "/usr/local/bin"]
        let path = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
        env["PATH"] = (extra.filter { !path.contains($0) } + [path]).joined(separator: ":")
        env["PYTHONUNBUFFERED"] = "1"
        return env
    }

    static func isReachable(_ baseURL: URL) async -> Bool {
        var req = URLRequest(url: baseURL.appendingPathComponent("api/status"))
        req.timeoutInterval = 1.5
        guard let (_, response) = try? await URLSession.shared.data(for: req),
              let http = response as? HTTPURLResponse else { return false }
        return http.statusCode == 200
    }
}
