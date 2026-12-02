import Foundation
import Observation

@Observable
@MainActor
public final class VegaClient {
    public let baseURL: URL

    public var wsURL: URL {
        var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) ?? URLComponents()
        components.scheme = (baseURL.scheme?.lowercased() == "https") ? "wss" : "ws"
        let basePath = components.path.hasSuffix("/") ? String(components.path.dropLast()) : components.path
        components.path = basePath + "/ws"
        return components.url ?? URL(string: "ws://127.0.0.1:7777/ws")!
    }

    public var connected: Bool = false
    public var status: VegaStatus?
    public var rawOrb: OrbState = .offline
    public var voice: VoiceStatus?
    public var messages: [ChatMessage] = []
    public var approvals: [ApprovalRequest] = []
    public var vitals: SystemVitals?
    public var media: MediaSnapshot?
    public var routeMode: RouteMode = .auto

    /// Effective orb state: voice activity takes precedence over brain state.
    public var orb: OrbState {
        switch voice?.state {
        case "listening", "transcribing":
            return .listening
        case "speaking":
            return .speaking
        default:
            return rawOrb
        }
    }

    public var latestAssistantMessage: ChatMessage? {
        messages.last(where: { $0.role == .assistant })
    }

    public var latestUserMessage: ChatMessage? {
        messages.last(where: { $0.role == .user })
    }

    @ObservationIgnored private let session: URLSession
    @ObservationIgnored private var webSocketTask: URLSessionWebSocketTask?
    @ObservationIgnored private var wsLoopTask: Task<Void, Never>?
    @ObservationIgnored private var vitalsTask: Task<Void, Never>?
    @ObservationIgnored private var historyTask: Task<Void, Never>?
    @ObservationIgnored private var hasLoadedHistory: Bool = false

    public init(baseURL: URL? = nil, session: URLSession = .shared) {
        if let baseURL {
            self.baseURL = baseURL
        } else if let env = ProcessInfo.processInfo.environment["VEGA_CORE_URL"]?
            .trimmingCharacters(in: .whitespacesAndNewlines),
            !env.isEmpty,
            let url = URL(string: env)
        {
            self.baseURL = url
        } else {
            self.baseURL = URL(string: "http://127.0.0.1:7777")!
        }
        self.session = session
    }

    // MARK: - Lifecycle

    public func start() {
        guard wsLoopTask == nil else { return }

        historyTask = Task { [weak self] in
            await self?.loadHistory()
        }

        wsLoopTask = Task { [weak self] in
            await self?.runWebSocketLoop()
        }

        vitalsTask = Task { [weak self] in
            await self?.runVitalsLoop()
        }
    }

    public func stop() {
        wsLoopTask?.cancel()
        wsLoopTask = nil
        vitalsTask?.cancel()
        vitalsTask = nil
        historyTask?.cancel()
        historyTask = nil

        webSocketTask?.cancel(with: .goingAway, reason: nil)
        webSocketTask = nil
        connected = false
        rawOrb = .offline
    }

    // MARK: - Outbound Actions

    public func send(_ rawText: String, overrideMode: RouteMode? = nil) {
        let mode = overrideMode ?? routeMode
        let payloadText = mode.applyPrefix(to: rawText)
        guard !payloadText.isEmpty else { return }
        sendJSON(WSMessagePayload(type: "message", text: payloadText))
    }

    public func answerApproval(id: String, approved: Bool) {
        sendJSON(WSApprovalPayload(type: "approval", id: id, approved: approved))
        approvals.removeAll { $0.id == id }
    }

    public func pushToTalk() {
        postVoice(path: "/api/voice/listen")
    }

    public func stopSpeaking() {
        postVoice(path: "/api/voice/stop")
    }

    public func toggleWake() {
        setWake(!(voice?.wake ?? false))
    }

    public func setWake(_ enabled: Bool) {
        let body = try? JSONEncoder().encode(WakePayload(enabled: enabled))
        postVoice(path: "/api/voice/wake", body: body)
    }

    public func toggleMute() {
        let nextMuted = !(media?.audio.muted ?? false)
        let body = try? JSONEncoder().encode(AudioPayload(muted: nextMuted, volume: nil, delta: nil))
        postMedia(path: "/api/media/audio", body: body, fallbackPrompt: nextMuted ? "Mute my Mac" : "Unmute my Mac")
    }

    public func spotifyAction(_ action: String) {
        let body = try? JSONEncoder().encode(SpotifyPayload(action: action, query: nil))
        postMedia(path: "/api/media/spotify", body: body, fallbackPrompt: "Spotify \(action)")
    }

    public func clearMessages() {
        messages.removeAll()
        guard let url = endpointURL(path: "/api/messages") else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "DELETE"
        let session = self.session
        Task {
            _ = try? await session.data(for: req)
        }
    }

    // MARK: - State Machine

    public func apply(_ event: WireEvent) {
        switch event {
        case .hello(let status, let state):
            self.status = status
            self.rawOrb = state

        case .state(let state):
            self.rawOrb = state

        case .user(let text, let source, let ts):
            messages.append(
                ChatMessage(
                    role: .user,
                    text: text,
                    source: source,
                    streaming: false,
                    timestamp: ts
                )
            )
            trimMessagesIfNeeded()

        case .route(let target, let reason, let model):
            updateLive { message in
                message.route = target
                message.reason = reason
                message.model = model
            }

        case .token(let piece):
            updateLive { message in
                message.text += piece
            }

        case .segment:
            updateLive { message in
                message.text += "\n\n"
            }

        case .toolCall(let name, let argsSummary):
            updateLive { message in
                message.tools.append(ToolStep(name: name, argsSummary: argsSummary))
            }

        case .toolResult(let name, let result):
            updateLive { message in
                if let idx = message.tools.lastIndex(where: { $0.name == name && $0.result == nil }) {
                    message.tools[idx].result = result
                    message.tools[idx].finishedAt = Date()
                }
            }

        case .error(let message):
            updateLive { current in
                current.errors.append(message)
            }

        case .done(let route, let text):
            updateLive { message in
                let trimmed = message.text.trimmingCharacters(in: .whitespacesAndNewlines)
                message.text = trimmed.isEmpty ? text : trimmed
                if let route {
                    message.route = route
                }
                message.streaming = false
            }

        case .voice(let voiceStatus):
            self.voice = voiceStatus

        case .approvalRequest(let request):
            if !approvals.contains(where: { $0.id == request.id }) {
                approvals.append(request)
            }

        case .approvalClosed(let id):
            approvals.removeAll { $0.id == id }

        case .unknown:
            break
        }
    }

    // MARK: - Internal Helpers

    private func updateLive(_ mutate: (inout ChatMessage) -> Void) {
        if let lastIndex = messages.indices.last,
           messages[lastIndex].role == .assistant,
           messages[lastIndex].streaming
        {
            mutate(&messages[lastIndex])
        } else {
            var fresh = ChatMessage(role: .assistant, text: "", streaming: true)
            mutate(&fresh)
            messages.append(fresh)
            trimMessagesIfNeeded()
        }
    }

    private func trimMessagesIfNeeded() {
        let maxStored = 200
        if messages.count > maxStored {
            messages.removeFirst(messages.count - maxStored)
        }
    }

    private func runWebSocketLoop() async {
        var reconnectDelay: Double = 2.0

        while !Task.isCancelled {
            let task = session.webSocketTask(with: wsURL)
            webSocketTask = task
            task.resume()

            do {
                while !Task.isCancelled {
                    let frame = try await task.receive()
                    if !connected {
                        connected = true
                        reconnectDelay = 2.0
                        if !hasLoadedHistory {
                            Task { [weak self] in
                                await self?.loadHistory()
                            }
                        }
                    }

                    let data: Data
                    switch frame {
                    case .string(let text):
                        data = Data(text.utf8)
                    case .data(let raw):
                        data = raw
                    @unknown default:
                        continue
                    }

                    let event = ProtocolParser.parseWireEvent(from: data)
                    apply(event)
                }
            } catch {
                // Connection dropped or refused; fall through to reconnect.
            }

            task.cancel(with: .goingAway, reason: nil)
            if webSocketTask === task {
                webSocketTask = nil
            }
            connected = false
            rawOrb = .offline

            if Task.isCancelled { break }
            try? await Task.sleep(for: .seconds(reconnectDelay))
            reconnectDelay = min(reconnectDelay * 1.5, 10.0)
        }
    }

    private func runVitalsLoop() async {
        while !Task.isCancelled {
            await fetchVitals()
            try? await Task.sleep(for: .seconds(5))
        }
    }

    private func loadHistory() async {
        guard let url = endpointURL(
            path: "/api/messages",
            queryItems: [URLQueryItem(name: "limit", value: "30")]
        ) else { return }

        guard let (data, response) = try? await session.data(from: url),
              let http = response as? HTTPURLResponse,
              (200..<300).contains(http.statusCode),
              let rows = try? JSONDecoder().decode([StoredMessage].self, from: data)
        else { return }

        hasLoadedHistory = true
        if messages.isEmpty {
            messages = rows.map { row in
                ChatMessage(
                    id: "db\(row.id)",
                    role: row.role == "user" ? .user : .assistant,
                    text: row.content,
                    route: row.route.flatMap(VegaRoute.init(rawValue:)),
                    streaming: false,
                    timestamp: Date(timeIntervalSince1970: row.ts)
                )
            }
        }
    }

    private func fetchVitals() async {
        if let url = endpointURL(path: "/api/system"),
           let (data, response) = try? await session.data(from: url),
           let http = response as? HTTPURLResponse,
           (200..<300).contains(http.statusCode),
           let decoded = try? JSONDecoder().decode(SystemVitals.self, from: data)
        {
            vitals = decoded
        }

        if let murl = endpointURL(path: "/api/media"),
           let (mdata, mresp) = try? await session.data(from: murl),
           let mhttp = mresp as? HTTPURLResponse,
           (200..<300).contains(mhttp.statusCode),
           let decodedMedia = try? JSONDecoder().decode(MediaSnapshot.self, from: mdata)
        {
            media = decodedMedia
        }
    }

    private func postMedia(path: String, body: Data?, fallbackPrompt: String) {
        guard let url = endpointURL(path: path) else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        let session = self.session
        Task { [weak self] in
            guard let (data, response) = try? await session.data(for: req),
                  let http = response as? HTTPURLResponse,
                  (200..<300).contains(http.statusCode),
                  let decoded = try? JSONDecoder().decode(MediaSnapshot.self, from: data)
            else {
                self?.send(fallbackPrompt, overrideMode: .local)
                return
            }
            self?.media = decoded
        }
    }

    private func postVoice(path: String, body: Data? = nil) {
        guard let url = endpointURL(path: path) else { return }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = body
        let session = self.session
        Task { [weak self] in
            guard let (data, response) = try? await session.data(for: req),
                  let http = response as? HTTPURLResponse,
                  (200..<300).contains(http.statusCode),
                  let decoded = try? JSONDecoder().decode(VoiceStatus.self, from: data)
            else { return }
            self?.voice = decoded
        }
    }

    private func sendJSON<T: Encodable & Sendable>(_ payload: T) {
        guard let task = webSocketTask else { return }
        guard let data = try? JSONEncoder().encode(payload),
              let text = String(data: data, encoding: .utf8)
        else { return }
        Task {
            try? await task.send(.string(text))
        }
    }

    private func endpointURL(path: String, queryItems: [URLQueryItem]? = nil) -> URL? {
        var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false)
        let currentPath = components?.path ?? ""
        let basePath = currentPath.hasSuffix("/") ? String(currentPath.dropLast()) : currentPath
        components?.path = basePath + path
        components?.queryItems = queryItems
        return components?.url
    }
}

// MARK: - Wire Payloads

private struct WSMessagePayload: Encodable, Sendable {
    let type: String
    let text: String
}

private struct WSApprovalPayload: Encodable, Sendable {
    let type: String
    let id: String
    let approved: Bool
}

private struct WakePayload: Encodable, Sendable {
    let enabled: Bool
}

private struct AudioPayload: Encodable, Sendable {
    let muted: Bool?
    let volume: Int?
    let delta: Int?
}

private struct SpotifyPayload: Encodable, Sendable {
    let action: String?
    let query: String?
}

private struct StoredMessage: Decodable, Sendable {
    let id: Int
    let ts: Double
    let role: String
    let content: String
    let route: String?
}
