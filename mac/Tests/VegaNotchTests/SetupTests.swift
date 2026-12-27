import Foundation
import XCTest
@testable import VegaNotchCore

final class SetupTests: XCTestCase {

    // MARK: - parseEnv

    func testParseEnvHandlesCommentsQuotesAndInlineComments() {
        let env = VegaInstall.parseEnv("""
        # ── VEGA configuration
        VEGA_USER_NAME=Aakash

        VEGA_LOCAL_MODEL="qwen3.5:4b"
        VEGA_STT_MODEL=base.en        # tiny.en · base.en
        VEGA_CLOUD_BASE_URL=
        OLLAMA_HOST = 'http://localhost:11434'
        """)
        XCTAssertEqual(env["VEGA_USER_NAME"], "Aakash")
        XCTAssertEqual(env["VEGA_LOCAL_MODEL"], "qwen3.5:4b")
        XCTAssertEqual(env["VEGA_STT_MODEL"], "base.en")
        XCTAssertEqual(env["VEGA_CLOUD_BASE_URL"], "")
        XCTAssertEqual(env["OLLAMA_HOST"], "http://localhost:11434")
        XCTAssertNil(env["# ── VEGA configuration"])
    }

    // MARK: - locate

    func testLocatePrefersEnvironmentAndSkipsInvalidFolders() throws {
        let fm = FileManager.default
        let tmp = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let valid = tmp.appendingPathComponent("vega")
        try fm.createDirectory(at: valid.appendingPathComponent("core/vega"), withIntermediateDirectories: true)
        try fm.createDirectory(at: valid.appendingPathComponent(".venv/bin"), withIntermediateDirectories: true)
        fm.createFile(atPath: valid.appendingPathComponent("core/vega/__main__.py").path, contents: Data())
        let python = valid.appendingPathComponent(".venv/bin/python")
        fm.createFile(atPath: python.path, contents: Data("#!/bin/sh\n".utf8),
                      attributes: [.posixPermissions: 0o755])
        defer { try? fm.removeItem(at: tmp) }

        let defaults = try XCTUnwrap(UserDefaults(suiteName: UUID().uuidString))
        defaults.set(tmp.appendingPathComponent("nope").path, forKey: VegaInstall.defaultsKey)

        let fromEnv = VegaInstall.locate(environment: ["VEGA_HOME": valid.path], defaults: defaults,
                                         infoDictionary: nil)
        XCTAssertEqual(fromEnv?.root, valid.standardizedFileURL)

        let fromPlist = VegaInstall.locate(environment: [:], defaults: defaults,
                                           infoDictionary: [VegaInstall.infoPlistKey: valid.path])
        XCTAssertEqual(fromPlist?.root, valid.standardizedFileURL, "falls through the invalid saved folder")

        XCTAssertNil(VegaInstall.locate(environment: [:], defaults: defaults, infoDictionary: nil))
    }

    // MARK: - modelInstalled

    func testModelInstalledMatchesTagsAndLatest() {
        let tags = Data(#"{"models":[{"name":"qwen3.5:4b"},{"name":"nomic-embed-text:latest"}]}"#.utf8)
        XCTAssertTrue(SetupChecks.modelInstalled(tagsJSON: tags, model: "qwen3.5:4b"))
        XCTAssertTrue(SetupChecks.modelInstalled(tagsJSON: tags, model: "nomic-embed-text"))
        XCTAssertFalse(SetupChecks.modelInstalled(tagsJSON: tags, model: "qwen3.5"))
        XCTAssertFalse(SetupChecks.modelInstalled(tagsJSON: Data("oops".utf8), model: "qwen3.5:4b"))
    }

    // MARK: - restartDelay

    func testRestartDelayBacksOffAndCaps() {
        XCTAssertEqual(SetupChecks.restartDelay(afterCrashes: 1), 2)
        XCTAssertEqual(SetupChecks.restartDelay(afterCrashes: 2), 4)
        XCTAssertEqual(SetupChecks.restartDelay(afterCrashes: 4), 16)
        XCTAssertEqual(SetupChecks.restartDelay(afterCrashes: 10), 60)
    }

    func testFolderAccessReadsWithoutBlockingTheCaller() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let file = dir.appendingPathComponent("__main__.py")
        try Data("print('hi')".utf8).write(to: file)

        let readable = await FolderAccess.check(file)
        XCTAssertEqual(readable, .granted)
        let missing = await FolderAccess.check(dir.appendingPathComponent("nope.py"))
        XCTAssertEqual(missing, .granted, "a missing file isn't an access problem")

        try FileManager.default.setAttributes([.posixPermissions: 0o000], ofItemAtPath: file.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o644], ofItemAtPath: file.path) }
        XCTAssertEqual(FolderAccess.read(file), .denied)
    }
}
