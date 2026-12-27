import Foundation

/// One row of the first-run checklist.
public enum SetupItem: String, CaseIterable, Sendable, Identifiable {
    case install
    case core
    case ollama
    case model
    case voice
    case microphone

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .install: return "VEGA folder"
        case .core: return "VEGA Core"
        case .ollama: return "Ollama"
        case .model: return "Local model"
        case .voice: return "Voice models"
        case .microphone: return "Microphone"
        }
    }

    /// Optional items don't block VEGA from answering typed messages.
    public var isOptional: Bool {
        self == .voice || self == .microphone
    }
}

public enum SetupState: Sendable, Equatable {
    case unknown
    case ok(String)
    case missing(String)
    case working(String)

    public var isOK: Bool {
        if case .ok = self { return true }
        return false
    }

    public var detail: String {
        switch self {
        case .unknown: return "Checking…"
        case .ok(let s), .missing(let s), .working(let s): return s
        }
    }
}

public enum SetupChecks {
    /// Kokoro files `python -m vega voice-setup` downloads (see core/vega/voice/tts.py).
    public static let kokoroFiles = ["kokoro-v1.0.int8.onnx", "voices-v1.0.bin"]

    /// Whether `/api/tags` from Ollama lists `model`. A bare name matches its `:latest` tag.
    public static func modelInstalled(tagsJSON: Data, model: String) -> Bool {
        struct Tags: Decodable {
            struct Model: Decodable { let name: String }
            let models: [Model]
        }
        guard let tags = try? JSONDecoder().decode(Tags.self, from: tagsJSON) else { return false }
        let wanted = normalize(model)
        return tags.models.contains { normalize($0.name) == wanted }
    }

    static func normalize(_ name: String) -> String {
        let lower = name.lowercased()
        return lower.contains(":") ? lower : lower + ":latest"
    }

    public static func voiceModelsPresent(in kokoroDir: URL, fileManager: FileManager = .default) -> Bool {
        kokoroFiles.allSatisfy {
            fileManager.fileExists(atPath: kokoroDir.appendingPathComponent($0).path)
        }
    }

    /// Seconds to wait before restarting Core after it exits: doubles per quick crash, capped at a minute.
    public static func restartDelay(afterCrashes crashes: Int) -> Double {
        min(60, 2 * pow(2, Double(max(0, crashes - 1))))
    }
}
