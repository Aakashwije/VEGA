import Foundation

public enum VegaRoute: String, Codable, Sendable, Equatable {
    case local
    case cloud
}

public enum RouteMode: String, CaseIterable, Sendable, Equatable {
    case auto
    case local
    case cloud

    public var label: String {
        switch self {
        case .auto: return "Auto"
        case .local: return "Local"
        case .cloud: return "Cloud"
        }
    }

    public func applyPrefix(to raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        let lower = trimmed.lowercased()
        if lower.hasPrefix("/think") || lower.hasPrefix("/local") {
            return trimmed
        }
        switch self {
        case .auto: return trimmed
        case .local: return "/local \(trimmed)"
        case .cloud: return "/think \(trimmed)"
        }
    }
}

public enum OrbState: String, Codable, Sendable, Equatable {
    case idle
    case thinking
    case deep
    case offline
    case listening
    case speaking

    public var isActive: Bool {
        switch self {
        case .thinking, .deep, .listening, .speaking:
            return true
        case .idle, .offline:
            return false
        }
    }

    public var headline: String {
        switch self {
        case .idle: return "Ready"
        case .thinking: return "Thinking locally…"
        case .deep: return "Deep thinking…"
        case .offline: return "Core offline"
        case .listening: return "Listening…"
        case .speaking: return "Speaking"
        }
    }
}

public struct VoiceStatus: Codable, Sendable, Equatable {
    public let state: String
    public let wake: Bool
    public let wakeWord: String
    public let tts: String
    public let stt: String
    public let error: String?

    enum CodingKeys: String, CodingKey {
        case state
        case wake
        case wakeWord = "wake_word"
        case tts
        case stt
        case error
    }

    public init(
        state: String,
        wake: Bool,
        wakeWord: String,
        tts: String,
        stt: String,
        error: String? = nil
    ) {
        self.state = state
        self.wake = wake
        self.wakeWord = wakeWord
        self.tts = tts
        self.stt = stt
        self.error = error
    }
}

public struct VegaStatus: Codable, Sendable, Equatable {
    public let localModel: String
    public let cloudModel: String?
    public let userName: String

    enum CodingKeys: String, CodingKey {
        case localModel = "local_model"
        case cloudModel = "cloud_model"
        case userName = "user_name"
    }

    public init(localModel: String, cloudModel: String?, userName: String) {
        self.localModel = localModel
        self.cloudModel = cloudModel
        self.userName = userName
    }
}

public struct ToolStep: Identifiable, Sendable, Equatable {
    public let id: String
    public let name: String
    public let argsSummary: String
    public var result: String?
    public let startedAt: Date
    public var finishedAt: Date?

    public init(
        id: String = UUID().uuidString,
        name: String,
        argsSummary: String = "",
        result: String? = nil,
        startedAt: Date = Date(),
        finishedAt: Date? = nil
    ) {
        self.id = id
        self.name = name
        self.argsSummary = argsSummary
        self.result = result
        self.startedAt = startedAt
        self.finishedAt = finishedAt
    }

    public var isDone: Bool { result != nil }
    public var displayName: String { name.replacingOccurrences(of: "_", with: " ") }
}

public struct ChatMessage: Identifiable, Sendable, Equatable {
    public enum Role: String, Sendable, Equatable {
        case user
        case assistant
    }

    public let id: String
    public let role: Role
    public var text: String
    public var source: String?
    public var route: VegaRoute?
    public var reason: String?
    public var model: String?
    public var tools: [ToolStep]
    public var errors: [String]
    public var streaming: Bool
    public let timestamp: Date

    public init(
        id: String = UUID().uuidString,
        role: Role,
        text: String,
        source: String? = nil,
        route: VegaRoute? = nil,
        reason: String? = nil,
        model: String? = nil,
        tools: [ToolStep] = [],
        errors: [String] = [],
        streaming: Bool = false,
        timestamp: Date = Date()
    ) {
        self.id = id
        self.role = role
        self.text = text
        self.source = source
        self.route = route
        self.reason = reason
        self.model = model
        self.tools = tools
        self.errors = errors
        self.streaming = streaming
        self.timestamp = timestamp
    }
}

public struct ApprovalRequest: Identifiable, Sendable, Equatable {
    public let id: String
    public let tool: String
    public let detail: String
    public let label: String
    public let command: String
    public let receivedAt: Date
    public let timeoutSeconds: TimeInterval

    public init(
        id: String,
        tool: String,
        detail: String,
        label: String,
        command: String,
        receivedAt: Date = Date(),
        timeoutSeconds: TimeInterval = 180
    ) {
        self.id = id
        self.tool = tool
        self.detail = detail
        self.label = label
        self.command = command
        self.receivedAt = receivedAt
        self.timeoutSeconds = timeoutSeconds
    }

    public func remainingSeconds(at now: Date = Date()) -> Int {
        max(0, Int(ceil(timeoutSeconds - now.timeIntervalSince(receivedAt))))
    }

    public func progress(at now: Date = Date()) -> Double {
        let elapsed = now.timeIntervalSince(receivedAt)
        return min(1.0, max(0.0, (timeoutSeconds - elapsed) / max(1, timeoutSeconds)))
    }
}

public struct SystemVitals: Codable, Sendable, Equatable {
    public struct MemoryInfo: Codable, Sendable, Equatable {
        public let used: Double
        public let total: Double
    }
    public struct DiskInfo: Codable, Sendable, Equatable {
        public let free: Double
        public let total: Double
    }
    public struct BatteryInfo: Codable, Sendable, Equatable {
        public let percent: Double
        public let plugged: Bool
    }

    public let cpu: Double
    public let memory: MemoryInfo
    public let disk: DiskInfo
    public let battery: BatteryInfo?

    public var memoryGBUsed: Double { memory.used / 1_073_741_824.0 }
    public var memoryGBTotal: Double { memory.total / 1_073_741_824.0 }
    public var diskGBFree: Double { disk.free / 1_073_741_824.0 }
}

public enum NotchPresentation: Equatable, Sendable {
    case compact     // Sits sleekly in/around the physical notch
    case peek        // Slightly expanded horizontal wings (hover or live activity)
    case expanded    // Full drop-down HUD with quick ask, live stream & controls
    case approval    // Priority pop-down when shell approval is waiting
}

public struct AudioSnapshot: Codable, Sendable, Equatable {
    public let volume: Int
    public let muted: Bool

    public init(volume: Int, muted: Bool) {
        self.volume = volume
        self.muted = muted
    }
}

public struct SpotifySnapshot: Codable, Sendable, Equatable {
    public let running: Bool
    public let playing: Bool
    public let track: String
    public let artist: String
    public let album: String

    public init(running: Bool, playing: Bool, track: String, artist: String, album: String) {
        self.running = running
        self.playing = playing
        self.track = track
        self.artist = artist
        self.album = album
    }
}

public struct TimerSnapshot: Codable, Identifiable, Sendable, Equatable {
    public let id: Int
    public let label: String
    public let remainingSeconds: Int
    public let endsAt: Double

    enum CodingKeys: String, CodingKey {
        case id
        case label
        case remainingSeconds = "remaining_seconds"
        case endsAt = "ends_at"
    }
}

public struct MediaSnapshot: Codable, Sendable, Equatable {
    public let audio: AudioSnapshot
    public let spotify: SpotifySnapshot
    public let timers: [TimerSnapshot]

    public init(audio: AudioSnapshot, spotify: SpotifySnapshot, timers: [TimerSnapshot] = []) {
        self.audio = audio
        self.spotify = spotify
        self.timers = timers
    }
}
