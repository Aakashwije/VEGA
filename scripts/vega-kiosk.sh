#!/usr/bin/env bash
# Open the VEGA dashboard on Linux: full screen (kiosk) by default, or as a normal app window.
#
#   ./scripts/vega-kiosk.sh            # full screen, touch-friendly kiosk view
#   ./scripts/vega-kiosk.sh --window   # the full dashboard in an app window
#
# Starts VEGA Core's user service if it isn't running, and waits for it.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODE=kiosk
[ "${1:-}" = "--window" ] && MODE=window

PORT="$(grep -E '^VEGA_PORT=' "$ROOT/.env" 2>/dev/null | tail -n1 | cut -d= -f2 | awk '{print $1}' || true)"
BASE="http://127.0.0.1:${PORT:-7777}"
URL="$BASE/"
[ "$MODE" = kiosk ] && URL="$BASE/?kiosk=1"

if ! curl -fs "$BASE/api/status" >/dev/null 2>&1; then
  systemctl --user start vega.service 2>/dev/null || true
  for _ in $(seq 1 90); do
    curl -fs "$BASE/api/status" >/dev/null 2>&1 && break
    sleep 1
  done
fi

PROFILE="$ROOT/data/kiosk-browser"
for browser in chromium chromium-browser google-chrome google-chrome-stable; do
  if command -v "$browser" >/dev/null; then
    flags=(--app="$URL" --user-data-dir="$PROFILE" --no-first-run --noerrdialogs --disable-infobars
           --password-store=basic --autoplay-policy=no-user-gesture-required --check-for-update-interval=31536000)
    if [ "$MODE" = kiosk ]; then
      flags+=(--kiosk --start-fullscreen --overscroll-history-navigation=0 --disable-pinch)
    else
      flags+=("--window-size=1200,800")
    fi
    exec "$browser" "${flags[@]}"
  fi
done

if command -v firefox >/dev/null; then
  [ "$MODE" = kiosk ] && exec firefox --kiosk "$URL"
  exec firefox --new-window "$URL"
fi

exec xdg-open "$URL"
