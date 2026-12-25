# VEGA for Mac (Notch Edition)

Native SwiftUI + AppKit Dynamic Island & Menu Bar companion for VEGA Core.

## Highlights
- **Living Notch Island:** Hugs your MacBook's physical notch (with a sleek top-center floating pill on external displays without a notch) and morphs with 120Hz SwiftUI spring physics.
- **60/120fps Living Orb & Acoustic Waveform:** Dual tilted gyro orbits, rotating energy sweep, and live voice spectrum bars reacting to `idle`, `thinking`, `deep` (cloud), `listening`, and `speaking`.
- **Global `⌥Space` HUD:** Toggle the expanded Quick Ask HUD from anywhere on macOS without requiring Accessibility permissions.
- **Instant Shell Approvals:** When `run_shell` needs confirmation, the notch automatically pops down with a formatted command preview, 180s countdown bar, and **Allow (`⌘↩`) / Deny (`Esc`)** actions.
- **Native Menu Bar Companion:** Crisp VEGA star template icon with push-to-talk, `"Hey Vega"` wake toggle, live status, and 1-click launch to the full web dashboard.

- **Runs VEGA Core for you:** Starts Core from the repo's `.venv` on launch, restarts it with backoff if it crashes, and stops it on quit. If Core is already running, it just connects.
- **First-run setup:** Checks the VEGA folder, Core, Ollama, the local model, voice models and microphone access, with a one-click fix for each, plus **Open VEGA at login**.

## Architecture
- `Sources/VegaNotchCore/` — Pure, testable Swift library (`Models`, `ProtocolParser`, `@Observable` `VegaClient` WebSocket + REST).
- `Sources/VegaNotch/Window/` — Physical notch geometry detection (`NotchGeometry`) and click-through `NSPanel` manager (`NotchPanelController`).
- `Sources/VegaNotchCore/` also holds `VegaInstall` (finds the repo: `VEGA_HOME` → saved choice → `VEGAHome` in Info.plist) and `SetupChecks`.
- `Sources/VegaNotch/System/` — Carbon global hotkey (`GlobalHotkey`), native menu bar status item (`MenuBarController`), Core child process (`CoreSupervisor`) and the setup checklist (`SetupModel`).
- `Sources/VegaNotch/UI/` — Theme & concave notch shape (`NotchTheme`), Canvas living orb (`VegaOrbView`), Dynamic Island container (`NotchIslandView`), and Quick Ask + Approval views (`NotchExpandedViews`).
- `Tests/VegaNotchTests/` — XCTest suite covering wire protocol decoding, approval command parsing, routing prefixes, and client state transitions.

## Build & Run

```bash
# Run unit tests
cd mac && swift test

# Build VEGA.app bundle
cd mac && ./Scripts/build-app.sh

# Launch VEGA.app
open mac/build/VEGA.app

# Package a drag-to-Applications disk image
cd mac && ./Scripts/make-dmg.sh
```

`swift test` needs Xcode (XCTest isn't in the Command Line Tools). CI runs it on a macOS runner.

Make sure VEGA Core is running (`cd core && ../.venv/bin/python -m vega`) on `http://127.0.0.1:7777` (or override with `VEGA_CORE_URL`).
