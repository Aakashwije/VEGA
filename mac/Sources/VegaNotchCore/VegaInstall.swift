import Foundation

/// Where VEGA lives on disk: the repo checkout whose `.venv` runs VEGA Core.
///
/// Located, in order, from `VEGA_HOME`, the user's saved choice, then the path
/// `build-app.sh` baked into Info.plist (`VEGAHome`).
public struct VegaInstall: Sendable, Equatable {
    public static let defaultsKey = "VegaHome"
    public static let infoPlistKey = "VEGAHome"

    public let root: URL

    public init(root: URL) {
        self.root = root.standardizedFileURL
    }

    public var python: URL { root.appendingPathComponent(".venv/bin/python") }
    public var coreDir: URL { root.appendingPathComponent("core") }
    public var envFile: URL { root.appendingPathComponent(".env") }
    public var dataDir: URL { root.appendingPathComponent("data") }
    public var logFile: URL { dataDir.appendingPathComponent("logs/core.log") }
    public var kokoroDir: URL { dataDir.appendingPathComponent("models/kokoro") }
    public var dashboardDist: URL { root.appendingPathComponent("dashboard/dist") }

    /// The repo layout is present and the venv has a Python to run Core with.
    public func isValid(fileManager: FileManager = .default) -> Bool {
        fileManager.fileExists(atPath: coreDir.appendingPathComponent("vega/__main__.py").path)
            && fileManager.isExecutableFile(atPath: python.path)
    }

    public static func locate(
        environment: [String: String] = ProcessInfo.processInfo.environment,
        defaults: UserDefaults = .standard,
        infoDictionary: [String: Any]? = Bundle.main.infoDictionary,
        fileManager: FileManager = .default
    ) -> VegaInstall? {
        let candidates = [
            environment["VEGA_HOME"],
            defaults.string(forKey: defaultsKey),
            infoDictionary?[infoPlistKey] as? String,
        ]
        for case let path? in candidates where !path.isEmpty {
            let install = VegaInstall(root: URL(fileURLWithPath: (path as NSString).expandingTildeInPath))
            if install.isValid(fileManager: fileManager) {
                return install
            }
        }
        return nil
    }

    /// `KEY=value` pairs from the repo's `.env`, ignoring comments and blank lines.
    public func env(fileManager: FileManager = .default) -> [String: String] {
        guard let data = fileManager.contents(atPath: envFile.path),
              let text = String(data: data, encoding: .utf8) else { return [:] }
        return Self.parseEnv(text)
    }

    public static func parseEnv(_ text: String) -> [String: String] {
        var out: [String: String] = [:]
        for rawLine in text.split(whereSeparator: \.isNewline) {
            let line = rawLine.trimmingCharacters(in: .whitespaces)
            guard !line.isEmpty, !line.hasPrefix("#"), let eq = line.firstIndex(of: "=") else { continue }
            let key = line[..<eq].trimmingCharacters(in: .whitespaces)
            var value = String(line[line.index(after: eq)...])
            if let hash = value.range(of: " #") {
                value = String(value[..<hash.lowerBound])
            }
            value = value.trimmingCharacters(in: .whitespaces)
            if value.count >= 2, let first = value.first, let last = value.last,
               first == last, first == "\"" || first == "'" {
                value = String(value.dropFirst().dropLast())
            }
            out[key] = value
        }
        return out
    }

    public var localModel: String {
        let model = env()["VEGA_LOCAL_MODEL"] ?? ""
        return model.isEmpty ? "qwen3.5:4b" : model
    }
}
