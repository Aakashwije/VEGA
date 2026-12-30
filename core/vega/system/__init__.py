"""The computer VEGA runs on: a Mac, an Ubuntu (or other Linux) desktop, or an NVIDIA Jetson.

`host` is picked once at start-up. Set VEGA_PLATFORM=mac|linux|jetson to override
the guess. Code reads `system.host` at call time, so tests can swap it.
"""

from __future__ import annotations

import os
import sys

from .base import (
    APPS,
    AUDIO,
    CALENDAR,
    CLIPBOARD,
    DARK_MODE,
    LOCK,
    MEDIA,
    NOTIFY,
    REMINDERS,
    SCREEN_VISION,
    SCREENSHOT,
    Host,
    ScreenUnavailable,
    TimerManager,
    parse_spotify_uri,
)

__all__ = ["APPS", "AUDIO", "CALENDAR", "CLIPBOARD", "DARK_MODE", "LOCK", "MEDIA", "NOTIFY", "REMINDERS",
           "SCREEN_VISION", "SCREENSHOT", "Host", "ScreenUnavailable", "TimerManager", "parse_spotify_uri",
           "detect", "host", "timers", "media_snapshot"]


def detect(kind: str | None = None) -> Host:
    kind = (kind or os.getenv("VEGA_PLATFORM", "")).strip().lower()
    if not kind:
        if sys.platform == "darwin":
            kind = "mac"
        else:
            from .jetson import is_jetson

            kind = "jetson" if is_jetson() else "linux"
    if kind in {"mac", "macos", "darwin"}:
        from .macos import MacHost

        return MacHost()
    if kind == "jetson":
        from .jetson import JetsonHost

        return JetsonHost()
    from .linux import LinuxHost

    return LinuxHost()


host: Host = detect()


def _timer_done(label: str, message: str | None) -> None:
    title = "VEGA Reminder" if message else "VEGA Timer Done"
    host.notify(title, message or f"{label} has finished.")


timers = TimerManager(_timer_done)


def media_snapshot() -> dict:
    """Audio, music and timers for the dashboard."""
    return {
        "audio": host.get_audio_status() if host.has(AUDIO) else {"volume": 0, "muted": False},
        "spotify": host.now_playing() if host.has(MEDIA) else
        {"running": False, "playing": False, "track": "", "artist": "", "album": ""},
        "timers": timers.list_active(),
    }
