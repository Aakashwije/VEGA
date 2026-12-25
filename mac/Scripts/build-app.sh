#!/usr/bin/env bash
# Builds VEGA.app (native macOS Notch & Menu Bar app) with Retina AppIcon.icns.
set -euo pipefail

MAC_DIR="$(cd "$(dirname "$0")/.." && pwd)"
# The repo this app runs VEGA Core from (override with VEGA_HOME at build or run time).
VEGA_HOME="${VEGA_HOME:-$(cd "$MAC_DIR/.." && pwd)}"
VERSION="${VEGA_VERSION:-0.2.0}"
BUILD_DIR="$MAC_DIR/build"
APP_BUNDLE="$BUILD_DIR/VEGA.app"
CONTENTS="$APP_BUNDLE/Contents"
MACOS_DIR="$CONTENTS/MacOS"
RES_DIR="$CONTENTS/Resources"

echo "▸ Building VegaNotch (release)…"
cd "$MAC_DIR"
swift build -c release

BIN_PATH="$MAC_DIR/.build/release/VegaNotch"
if [ ! -x "$BIN_PATH" ]; then
  BIN_PATH="$(swift build -c release --show-bin-path)/VegaNotch"
fi

echo "▸ Assembling ${APP_BUNDLE}..."
rm -rf "$APP_BUNDLE"
mkdir -p "$MACOS_DIR" "$RES_DIR"
cp "$BIN_PATH" "$MACOS_DIR/VegaNotch"
chmod +x "$MACOS_DIR/VegaNotch"

# Render crisp Retina VEGA iconset using native CoreGraphics/AppKit + iconutil
ICONSET="$BUILD_DIR/AppIcon.iconset"
rm -rf "$ICONSET"
mkdir -p "$ICONSET"

swift - "$ICONSET" <<'SWIFT'
import AppKit
import Foundation

let outDir = CommandLine.arguments[1]

func renderIcon(px: Int) -> Data {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: px,
        pixelsHigh: px,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    )!
    rep.size = NSSize(width: px, height: px)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let ctx = NSGraphicsContext.current!.cgContext
    let s = CGFloat(px)

    // Rounded obsidian squircle matching assets/icon.svg
    let inset = s * 0.098
    let rect = CGRect(x: inset, y: inset, width: s - inset * 2, height: s - inset * 2)
    let radius = s * 0.18
    let bgPath = CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil)
    ctx.saveGState()
    ctx.addPath(bgPath)
    ctx.clip()

    let cs = CGColorSpaceCreateDeviceRGB()
    let colors = [
        CGColor(red: 0.086, green: 0.137, blue: 0.227, alpha: 1),
        CGColor(red: 0.039, green: 0.055, blue: 0.090, alpha: 1)
    ] as CFArray
    let grad = CGGradient(colorsSpace: cs, colors: colors, locations: [0, 0.78])!
    ctx.drawRadialGradient(
        grad,
        startCenter: CGPoint(x: s * 0.5, y: s * 0.56),
        startRadius: 0,
        endCenter: CGPoint(x: s * 0.5, y: s * 0.5),
        endRadius: s * 0.55,
        options: [.drawsAfterEndLocation]
    )
    ctx.restoreGState()

    // Subtle rim border
    ctx.addPath(bgPath)
    ctx.setStrokeColor(CGColor(red: 0.14, green: 0.18, blue: 0.26, alpha: 1))
    ctx.setLineWidth(max(1, s * 0.004))
    ctx.strokePath()

    // Orbital ring
    let cx = s * 0.5
    let cy = s * 0.5
    let ringR = s * 0.195
    ctx.setStrokeColor(CGColor(red: 0.486, green: 0.769, blue: 1.0, alpha: 1))
    ctx.setLineWidth(max(1.5, s * 0.021))
    ctx.strokeEllipse(in: CGRect(x: cx - ringR, y: cy - ringR, width: ringR * 2, height: ringR * 2))

    // 4-point VEGA star
    let outer = s * 0.27
    let ctrl = s * 0.035
    let star = CGMutablePath()
    star.move(to: CGPoint(x: cx, y: cy + outer))
    star.addCurve(to: CGPoint(x: cx + outer, y: cy),
                  control1: CGPoint(x: cx + ctrl, y: cy + ctrl),
                  control2: CGPoint(x: cx + ctrl, y: cy + ctrl))
    star.addCurve(to: CGPoint(x: cx, y: cy - outer),
                  control1: CGPoint(x: cx + ctrl, y: cy - ctrl),
                  control2: CGPoint(x: cx + ctrl, y: cy - ctrl))
    star.addCurve(to: CGPoint(x: cx - outer, y: cy),
                  control1: CGPoint(x: cx - ctrl, y: cy - ctrl),
                  control2: CGPoint(x: cx - ctrl, y: cy - ctrl))
    star.addCurve(to: CGPoint(x: cx, y: cy + outer),
                  control1: CGPoint(x: cx - ctrl, y: cy + ctrl),
                  control2: CGPoint(x: cx - ctrl, y: cy + ctrl))
    star.closeSubpath()

    ctx.addPath(star)
    ctx.setStrokeColor(CGColor(red: 0.055, green: 0.082, blue: 0.141, alpha: 1))
    ctx.setLineWidth(max(2, s * 0.028))
    ctx.strokePath()

    ctx.addPath(star)
    ctx.setFillColor(CGColor(red: 0.918, green: 0.957, blue: 1.0, alpha: 1))
    ctx.fillPath()

    // Orbiting blue satellite dot
    let dotR = max(1.5, s * 0.026)
    let dotX = cx + ringR * cos(.pi / 4)
    let dotY = cy + ringR * sin(.pi / 4)
    ctx.setFillColor(CGColor(red: 0.486, green: 0.769, blue: 1.0, alpha: 1))
    ctx.fillEllipse(in: CGRect(x: dotX - dotR, y: dotY - dotR, width: dotR * 2, height: dotR * 2))

    NSGraphicsContext.restoreGraphicsState()
    return rep.representation(using: .png, properties: [:])!
}

let specs: [(String, Int)] = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]

for (name, px) in specs {
    let url = URL(fileURLWithPath: outDir).appendingPathComponent(name)
    try! renderIcon(px: px).write(to: url)
}
SWIFT

iconutil -c icns "$ICONSET" -o "$RES_DIR/AppIcon.icns"
rm -rf "$ICONSET"

cat > "$CONTENTS/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDevelopmentRegion</key>
    <string>en</string>
    <key>CFBundleDisplayName</key>
    <string>VEGA</string>
    <key>CFBundleExecutable</key>
    <string>VegaNotch</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>ai.vega.notch</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleName</key>
    <string>VEGA</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>${VERSION}</string>
    <key>CFBundleVersion</key>
    <string>1</string>
    <key>LSMinimumSystemVersion</key>
    <string>14.0</string>
    <key>LSUIElement</key>
    <true/>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>VEGAHome</key>
    <string>${VEGA_HOME}</string>
    <key>NSMicrophoneUsageDescription</key>
    <string>VEGA listens for “Hey Vega” and your spoken commands. Audio is transcribed on this Mac.</string>
    <key>NSCalendarsFullAccessUsageDescription</key>
    <string>VEGA reads today's events for your morning briefing and when you ask about your schedule.</string>
    <key>NSCalendarsUsageDescription</key>
    <string>VEGA reads today's events for your morning briefing and when you ask about your schedule.</string>
    <key>NSAppleEventsUsageDescription</key>
    <string>VEGA controls apps like Spotify, Calendar and Reminders when you ask it to.</string>
    <key>NSAppTransportSecurity</key>
    <dict>
        <key>NSAllowsLocalNetworking</key>
        <true/>
    </dict>
</dict>
</plist>
PLIST

codesign --force --deep --sign - "$APP_BUNDLE" >/dev/null 2>&1 || true
echo "✓ Built $APP_BUNDLE"
