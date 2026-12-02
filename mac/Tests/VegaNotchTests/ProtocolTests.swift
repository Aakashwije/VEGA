import Foundation
import XCTest
@testable import VegaNotchCore

final class ProtocolTests: XCTestCase {

    // MARK: - parseApprovalDetail

    func testParseApprovalDetailRunShell() {
        let parsed = ProtocolParser.parseApprovalDetail(
            tool: "run_shell",
            detail: "command='git status'"
        )
        XCTAssertEqual(parsed.label, "Shell command")
        XCTAssertEqual(parsed.command, "git status")
    }

    func testParseApprovalDetailEscapedQuotesAndNewlines() {
        let singleQuoted = ProtocolParser.parseApprovalDetail(
            tool: "run_shell",
            detail: #"command='echo \'hello\' && echo \"world\"\nexit 0'"#
        )
        XCTAssertEqual(singleQuoted.label, "Shell command")
        XCTAssertEqual(singleQuoted.command, "echo 'hello' && echo \"world\"\nexit 0")

        let doubleQuoted = ProtocolParser.parseApprovalDetail(
            tool: "run_shell",
            detail: #"command="echo 'hi'""#
        )
        XCTAssertEqual(doubleQuoted.label, "Shell command")
        XCTAssertEqual(doubleQuoted.command, "echo 'hi'")
    }

    func testParseApprovalDetailNonShellAndFallback() {
        let namedKey = ProtocolParser.parseApprovalDetail(
            tool: "delete_file",
            detail: "path='/tmp/test.txt'"
        )
        XCTAssertEqual(namedKey.label, "path")
        XCTAssertEqual(namedKey.command, "/tmp/test.txt")

        let fallback = ProtocolParser.parseApprovalDetail(
            tool: "custom_action",
            detail: "unformatted detail payload"
        )
        XCTAssertEqual(fallback.label, "custom action")
        XCTAssertEqual(fallback.command, "unformatted detail payload")

        let mismatchedQuotes = ProtocolParser.parseApprovalDetail(
            tool: "run_shell",
            detail: "command='unterminated\""
        )
        XCTAssertEqual(mismatchedQuotes.label, "run shell")
        XCTAssertEqual(mismatchedQuotes.command, "command='unterminated\"")
    }

    // MARK: - parseWireEvent

    func testParseWireEventHello() {
        let json = """
        {"type":"hello","local_model":"qwen3:8b","cloud_model":"claude-sonnet-4-5","user_name":"Aakash","state":"idle"}
        """
        let event = ProtocolParser.parseWireEvent(from: Data(json.utf8))
        XCTAssertEqual(
            event,
            .hello(
                status: VegaStatus(
                    localModel: "qwen3:8b",
                    cloudModel: "claude-sonnet-4-5",
                    userName: "Aakash"
                ),
                state: .idle
            )
        )

        let nullCloudJSON = """
        {"type":"hello","local_model":"qwen3:8b","cloud_model":null,"user_name":"Aakash","state":"deep"}
        """
        let nullCloudEvent = ProtocolParser.parseWireEvent(from: Data(nullCloudJSON.utf8))
        XCTAssertEqual(
            nullCloudEvent,
            .hello(
                status: VegaStatus(localModel: "qwen3:8b", cloudModel: nil, userName: "Aakash"),
                state: .deep
            )
        )
    }

    func testParseWireEventRouteTokenAndDone() {
        let routeJSON = """
        {"type":"route","target":"cloud","reason":"explicit /think","model":"claude-sonnet-4-5"}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(routeJSON.utf8)),
            .route(target: .cloud, reason: "explicit /think", model: "claude-sonnet-4-5")
        )

        let tokenJSON = """
        {"type":"token","text":"Hello, "}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(tokenJSON.utf8)),
            .token("Hello, ")
        )

        let doneJSON = """
        {"type":"done","route":"cloud","text":"Hello, world!"}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(doneJSON.utf8)),
            .done(route: .cloud, text: "Hello, world!")
        )
    }

    func testParseWireEventToolCallAndResult() {
        let callJSON = """
        {"type":"tool_call","name":"open_app","args":{"name":"Safari","focus":true}}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(callJSON.utf8)),
            .toolCall(name: "open_app", argsSummary: "focus: true, name: Safari")
        )

        let resultJSON = """
        {"type":"tool_result","name":"open_app","result":"Opened Safari."}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(resultJSON.utf8)),
            .toolResult(name: "open_app", result: "Opened Safari.")
        )
    }

    func testParseWireEventApprovalRequestAndDefaults() {
        let withTimeoutJSON = """
        {"type":"approval_request","id":"abc123","tool":"run_shell","detail":"command='ls -la'","timeout":120}
        """
        let event = ProtocolParser.parseWireEvent(from: Data(withTimeoutJSON.utf8))
        guard case .approvalRequest(let req) = event else {
            return XCTFail("Expected .approvalRequest, got \(event)")
        }
        XCTAssertEqual(req.id, "abc123")
        XCTAssertEqual(req.tool, "run_shell")
        XCTAssertEqual(req.detail, "command='ls -la'")
        XCTAssertEqual(req.label, "Shell command")
        XCTAssertEqual(req.command, "ls -la")
        XCTAssertEqual(req.timeoutSeconds, 120)

        let defaultTimeoutJSON = """
        {"type":"approval_request","id":"def456","tool":"run_shell","detail":"command='pwd'"}
        """
        let defaultEvent = ProtocolParser.parseWireEvent(from: Data(defaultTimeoutJSON.utf8))
        guard case .approvalRequest(let defaultReq) = defaultEvent else {
            return XCTFail("Expected .approvalRequest, got \(defaultEvent)")
        }
        XCTAssertEqual(defaultReq.timeoutSeconds, 180)

        let closedJSON = """
        {"type":"approval_closed","id":"abc123"}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(closedJSON.utf8)),
            .approvalClosed(id: "abc123")
        )
    }

    func testParseWireEventVoiceAndUnknown() {
        let voiceJSON = """
        {"type":"voice","state":"listening","wake":true,"wake_word":"vega","tts":"kokoro","stt":"base.en"}
        """
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(voiceJSON.utf8)),
            .voice(
                VoiceStatus(
                    state: "listening",
                    wake: true,
                    wakeWord: "vega",
                    tts: "kokoro",
                    stt: "base.en",
                    error: nil
                )
            )
        )

        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data(#"{"type":"bogus"}"#.utf8)),
            .unknown
        )
        XCTAssertEqual(
            ProtocolParser.parseWireEvent(from: Data("not-json".utf8)),
            .unknown
        )
    }

    // MARK: - RouteMode.applyPrefix

    func testRouteModeApplyPrefix() {
        XCTAssertEqual(RouteMode.auto.applyPrefix(to: "what time is it"), "what time is it")
        XCTAssertEqual(RouteMode.local.applyPrefix(to: "what time is it"), "/local what time is it")
        XCTAssertEqual(RouteMode.cloud.applyPrefix(to: "design a compiler"), "/think design a compiler")

        // Already prefixed inputs should not be double-prefixed
        XCTAssertEqual(RouteMode.cloud.applyPrefix(to: "/local quick check"), "/local quick check")
        XCTAssertEqual(RouteMode.local.applyPrefix(to: "/think deep question"), "/think deep question")
        XCTAssertEqual(RouteMode.cloud.applyPrefix(to: "/THINK loud question"), "/THINK loud question")

        // Whitespace handling
        XCTAssertEqual(RouteMode.local.applyPrefix(to: "   "), "")
        XCTAssertEqual(RouteMode.cloud.applyPrefix(to: "  hello  "), "/think hello")
    }

    // MARK: - VegaClient State Machine

    @MainActor
    func testVegaClientTurnTransitions() {
        let client = VegaClient(baseURL: URL(string: "http://127.0.0.1:7777")!)
        XCTAssertEqual(client.wsURL.absoluteString, "ws://127.0.0.1:7777/ws")

        let httpsClient = VegaClient(baseURL: URL(string: "https://vega.local:8443/")!)
        XCTAssertEqual(httpsClient.wsURL.absoluteString, "wss://vega.local:8443/ws")

        let status = VegaStatus(localModel: "qwen3:8b", cloudModel: "claude", userName: "Aakash")
        client.apply(.hello(status: status, state: .idle))
        XCTAssertEqual(client.status, status)
        XCTAssertEqual(client.rawOrb, .idle)
        XCTAssertEqual(client.orb, .idle)

        let ts = Date(timeIntervalSince1970: 1_700_000_000)
        client.apply(.user(text: "Open Safari", source: "text", ts: ts))
        XCTAssertEqual(client.messages.count, 1)
        XCTAssertEqual(client.latestUserMessage?.text, "Open Safari")
        XCTAssertNil(client.latestAssistantMessage)

        client.apply(.state(.thinking))
        XCTAssertEqual(client.orb, .thinking)

        client.apply(.route(target: .local, reason: "fast local", model: "qwen3:8b"))
        XCTAssertEqual(client.messages.count, 2)
        XCTAssertEqual(client.latestAssistantMessage?.route, .local)
        XCTAssertEqual(client.latestAssistantMessage?.streaming, true)

        client.apply(.toolCall(name: "open_app", argsSummary: "name: Safari"))
        XCTAssertEqual(client.latestAssistantMessage?.tools.count, 1)
        XCTAssertEqual(client.latestAssistantMessage?.tools.first?.isDone, false)

        client.apply(.toolResult(name: "open_app", result: "Opened Safari."))
        XCTAssertEqual(client.latestAssistantMessage?.tools.first?.isDone, true)
        XCTAssertEqual(client.latestAssistantMessage?.tools.first?.result, "Opened Safari.")

        client.apply(.token("Done. "))
        client.apply(.token("Safari is open."))
        XCTAssertEqual(client.latestAssistantMessage?.text, "Done. Safari is open.")

        client.apply(.done(route: .local, text: "Done. Safari is open."))
        XCTAssertEqual(client.latestAssistantMessage?.streaming, false)
        XCTAssertEqual(client.latestAssistantMessage?.text, "Done. Safari is open.")

        client.apply(.state(.idle))
        XCTAssertEqual(client.orb, .idle)
    }

    @MainActor
    func testVegaClientApprovalsAndVoiceOrbPrecedence() {
        let client = VegaClient(baseURL: URL(string: "http://127.0.0.1:7777")!)
        client.apply(.state(.thinking))

        let approval = ApprovalRequest(
            id: "req-1",
            tool: "run_shell",
            detail: "command='git status'",
            label: "Shell command",
            command: "git status",
            timeoutSeconds: 180
        )
        client.apply(.approvalRequest(approval))
        XCTAssertEqual(client.approvals.count, 1)
        XCTAssertEqual(client.approvals.first?.id, "req-1")

        client.apply(.approvalClosed(id: "req-1"))
        XCTAssertTrue(client.approvals.isEmpty)

        // Voice state takes precedence over rawOrb when listening, transcribing, or speaking
        client.apply(.voice(VoiceStatus(state: "listening", wake: true, wakeWord: "vega", tts: "say", stt: "base")))
        XCTAssertEqual(client.orb, .listening)

        client.apply(.voice(VoiceStatus(state: "transcribing", wake: true, wakeWord: "vega", tts: "say", stt: "base")))
        XCTAssertEqual(client.orb, .listening)

        client.apply(.voice(VoiceStatus(state: "speaking", wake: true, wakeWord: "vega", tts: "say", stt: "base")))
        XCTAssertEqual(client.orb, .speaking)

        client.apply(.voice(VoiceStatus(state: "sleeping", wake: true, wakeWord: "vega", tts: "say", stt: "base")))
        XCTAssertEqual(client.orb, .thinking)
    }
}
