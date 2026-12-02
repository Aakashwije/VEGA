import Foundation

public enum WireEvent: Sendable, Equatable {
    case hello(status: VegaStatus, state: OrbState)
    case state(OrbState)
    case user(text: String, source: String?, ts: Date)
    case route(target: VegaRoute, reason: String?, model: String?)
    case token(String)
    case segment
    case toolCall(name: String, argsSummary: String)
    case toolResult(name: String, result: String)
    case error(String)
    case done(route: VegaRoute?, text: String)
    case voice(VoiceStatus)
    case approvalRequest(ApprovalRequest)
    case approvalClosed(id: String)
    case unknown
}

public enum ProtocolParser {
    /// Parse tool detail like `command='ls -la'` into a clean human-readable `(label, command)` pair.
    public static func parseApprovalDetail(tool: String, detail: String) -> (label: String, command: String) {
        if let eqIndex = detail.firstIndex(of: "=") {
            let key = String(detail[..<eqIndex])
            let valueSlice = detail[detail.index(after: eqIndex)...]
            if isValidIdentifier(key),
               valueSlice.count >= 2,
               let firstQuote = valueSlice.first,
               let lastQuote = valueSlice.last,
               (firstQuote == "'" || firstQuote == "\""),
               firstQuote == lastQuote
            {
                let inner = String(valueSlice.dropFirst().dropLast())
                let unescaped = inner
                    .replacingOccurrences(of: "\\n", with: "\n")
                    .replacingOccurrences(of: "\\'", with: "'")
                    .replacingOccurrences(of: "\\\"", with: "\"")
                let label = tool == "run_shell" ? "Shell command" : key
                return (label: label, command: unescaped)
            }
        }
        return (label: tool.replacingOccurrences(of: "_", with: " "), command: detail)
    }

    /// Decode a raw JSON WebSocket frame from VEGA Core into a typed `WireEvent`.
    public static func parseWireEvent(from data: Data) -> WireEvent {
        guard let obj = try? JSONSerialization.jsonObject(with: data),
              let dict = obj as? [String: Any],
              let type = dict["type"] as? String
        else {
            return .unknown
        }

        switch type {
        case "hello":
            let localModel = dict["local_model"] as? String ?? ""
            let cloudModel = dict["cloud_model"] as? String
            let userName = dict["user_name"] as? String ?? ""
            let stateStr = dict["state"] as? String ?? "idle"
            let state = OrbState(rawValue: stateStr) ?? .idle
            let status = VegaStatus(
                localModel: localModel,
                cloudModel: cloudModel,
                userName: userName
            )
            return .hello(status: status, state: state)

        case "state":
            guard let stateStr = dict["state"] as? String,
                  let orb = OrbState(rawValue: stateStr)
            else {
                return .unknown
            }
            return .state(orb)

        case "user":
            guard let text = dict["text"] as? String else {
                return .unknown
            }
            let source = dict["source"] as? String
            let ts: Date
            if let numericTS = doubleValue(dict["ts"]) {
                ts = Date(timeIntervalSince1970: numericTS)
            } else {
                ts = Date()
            }
            return .user(text: text, source: source, ts: ts)

        case "route":
            guard let targetStr = dict["target"] as? String,
                  let target = VegaRoute(rawValue: targetStr)
            else {
                return .unknown
            }
            let reason = dict["reason"] as? String
            let model = dict["model"] as? String
            return .route(target: target, reason: reason, model: model)

        case "token":
            guard let text = dict["text"] as? String else {
                return .unknown
            }
            return .token(text)

        case "segment":
            return .segment

        case "tool_call":
            guard let name = dict["name"] as? String else {
                return .unknown
            }
            let args = dict["args"] as? [String: Any] ?? [:]
            return .toolCall(name: name, argsSummary: summarizeArgs(args))

        case "tool_result":
            guard let name = dict["name"] as? String else {
                return .unknown
            }
            let result = dict["result"] as? String ?? ""
            return .toolResult(name: name, result: result)

        case "error":
            let message = dict["message"] as? String ?? "Unknown error"
            return .error(message)

        case "done":
            let route = (dict["route"] as? String).flatMap(VegaRoute.init(rawValue:))
            let text = dict["text"] as? String ?? ""
            return .done(route: route, text: text)

        case "voice":
            guard let state = dict["state"] as? String else {
                return .unknown
            }
            let wake = boolValue(dict["wake"]) ?? false
            let wakeWord = dict["wake_word"] as? String ?? "vega"
            let tts = dict["tts"] as? String ?? ""
            let stt = dict["stt"] as? String ?? ""
            let error = dict["error"] as? String
            return .voice(
                VoiceStatus(
                    state: state,
                    wake: wake,
                    wakeWord: wakeWord,
                    tts: tts,
                    stt: stt,
                    error: error
                )
            )

        case "approval_request":
            guard let id = dict["id"] as? String,
                  let tool = dict["tool"] as? String
            else {
                return .unknown
            }
            let detail = dict["detail"] as? String ?? ""
            let timeout = doubleValue(dict["timeout"]) ?? 180
            let parsed = parseApprovalDetail(tool: tool, detail: detail)
            return .approvalRequest(
                ApprovalRequest(
                    id: id,
                    tool: tool,
                    detail: detail,
                    label: parsed.label,
                    command: parsed.command,
                    receivedAt: Date(),
                    timeoutSeconds: timeout
                )
            )

        case "approval_closed":
            guard let id = dict["id"] as? String else {
                return .unknown
            }
            return .approvalClosed(id: id)

        default:
            return .unknown
        }
    }

    /// Format tool call arguments into a compact, deterministic single-line summary.
    public static func summarizeArgs(_ dict: [String: Any]) -> String {
        guard !dict.isEmpty else { return "" }
        let parts: [String] = dict.keys.sorted().map { key in
            let rendered = formatArgValue(dict[key])
            return "\(key): \(rendered)"
        }
        let joined = parts.joined(separator: ", ")
        return truncate(joined, limit: 120)
    }

    // MARK: - Helpers

    private static func isValidIdentifier(_ text: String) -> Bool {
        guard let first = text.unicodeScalars.first else { return false }
        guard isAsciiLetter(first) || first == "_" else { return false }
        return text.unicodeScalars.dropFirst().allSatisfy { scalar in
            isAsciiLetter(scalar) || isAsciiDigit(scalar) || scalar == "_"
        }
    }

    private static func isAsciiLetter(_ scalar: UnicodeScalar) -> Bool {
        (scalar >= "a" && scalar <= "z") || (scalar >= "A" && scalar <= "Z")
    }

    private static func isAsciiDigit(_ scalar: UnicodeScalar) -> Bool {
        scalar >= "0" && scalar <= "9"
    }

    private static func boolValue(_ raw: Any?) -> Bool? {
        guard let num = raw as? NSNumber else { return nil }
        if CFGetTypeID(num) == CFBooleanGetTypeID() {
            return num.boolValue
        }
        return nil
    }

    private static func doubleValue(_ raw: Any?) -> Double? {
        guard let num = raw as? NSNumber else { return nil }
        if CFGetTypeID(num) == CFBooleanGetTypeID() {
            return nil
        }
        return num.doubleValue
    }

    private static func formatArgValue(_ value: Any?) -> String {
        guard let value else { return "null" }
        if value is NSNull {
            return "null"
        }
        if let str = value as? String {
            let collapsed = str
                .replacingOccurrences(of: "\r\n", with: " ")
                .replacingOccurrences(of: "\n", with: " ")
                .replacingOccurrences(of: "\t", with: " ")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            return truncate(collapsed, limit: 60)
        }
        if let num = value as? NSNumber {
            if CFGetTypeID(num) == CFBooleanGetTypeID() {
                return num.boolValue ? "true" : "false"
            }
            return num.stringValue
        }
        if let array = value as? [Any] {
            return "[\(array.count) items]"
        }
        if let dict = value as? [String: Any] {
            return "{\(dict.count) keys}"
        }
        return truncate(String(describing: value), limit: 60)
    }

    private static func truncate(_ text: String, limit: Int) -> String {
        guard text.count > limit else { return text }
        let idx = text.index(text.startIndex, offsetBy: max(0, limit - 1))
        return String(text[..<idx]) + "…"
    }
}
