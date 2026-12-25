#!/usr/bin/env bash
# Packages VEGA.app into a drag-to-Applications disk image: build/VEGA-<version>.dmg
set -euo pipefail

MAC_DIR="$(cd "$(dirname "$0")/.." && pwd)"
BUILD_DIR="$MAC_DIR/build"
APP_BUNDLE="$BUILD_DIR/VEGA.app"

if [ "${1:-}" != "--no-build" ]; then
  "$MAC_DIR/Scripts/build-app.sh"
fi
if [ ! -d "$APP_BUNDLE" ]; then
  echo "✗ $APP_BUNDLE not found. Run Scripts/build-app.sh first." >&2
  exit 1
fi

VERSION="$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$APP_BUNDLE/Contents/Info.plist")"
DMG="$BUILD_DIR/VEGA-${VERSION}.dmg"
STAGE="$BUILD_DIR/dmg-stage"

echo "▸ Staging disk image…"
rm -rf "$STAGE" "$DMG"
mkdir -p "$STAGE"
cp -R "$APP_BUNDLE" "$STAGE/"
ln -s /Applications "$STAGE/Applications"

echo "▸ Creating ${DMG}…"
hdiutil create -quiet -volname "VEGA ${VERSION}" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG"
rm -rf "$STAGE"

# Ad-hoc signed: on first launch, right-click VEGA.app → Open (no Developer ID / notarization).
codesign --force --sign - "$DMG" >/dev/null 2>&1 || true
echo "✓ Built $DMG ($(du -h "$DMG" | cut -f1 | tr -d ' '))"
