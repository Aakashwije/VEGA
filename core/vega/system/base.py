"""What every host offers, and the parts that don't depend on the operating system."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Callable

# Capabilities a host may have. Tools that need one are offered only where it's there,
# so a small model never sees (or calls) a tool that can't work on this computer.
AUDIO = "audio"              # read and set the output volume
MEDIA = "media"              # control music playback
APPS = "apps"                # open and quit apps, open URLs
NOTIFY = "notify"            # desktop notifications
REMINDERS = "reminders"      # a native reminders app (Apple Reminders)
DARK_MODE = "dark_mode"
CLIPBOARD = "clipboard"
SCREENSHOT = "screenshot"    # save a screenshot to a file
SCREEN_VISION = "screen_vision"  # capture the screen for the vision model
LOCK = "lock"
CALENDAR = "calendar"        # a native calendar to read events from


class ScreenUnavailable(Exception):
    pass


def run(cmd: list[str], timeout: float = 8, **kw) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def which(*names: str) -> str | None:
    """The first of `names` that's installed, or None."""
    for name in names:
        if shutil.which(name):
            return name
    return None


MEDIA_ACTIONS = {
    "play": "play", "resume": "play",
    "pause": "pause", "stop": "pause",
    "toggle": "toggle", "playpause": "toggle",
    "next": "next", "skip": "next",
    "previous": "previous", "prev": "previous", "back": "previous",
}
STATUS_ACTIONS = {"status", "now", "now_playing", "current"}


def parse_spotify_uri(query: str) -> str | None:
    """Convert a Spotify URL or URI into a canonical `spotify:<type>:<id>` URI if present."""
    q = query.strip()
    if re.match(r"^spotify:(track|album|playlist|artist|episode|show):[A-Za-z0-9]+$", q):
        return q
    m = re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?(track|album|playlist|artist|episode|show)/([A-Za-z0-9]+)", q)
    if m:
        return f"spotify:{m.group(1)}:{m.group(2)}"
    return None


def nothing_playing(running: bool = False, player: str = "") -> dict:
    return {"running": running, "playing": False, "track": "", "artist": "", "album": "", "player": player}


class Host:
    """The computer VEGA runs on. Subclasses fill in what their OS can do."""

    kind = "unknown"     # mac | linux | jetson
    os_name = "unknown"  # shown in the dashboard, e.g. "macOS 26.1", "Ubuntu 22.04"
    device = "computer"  # how VEGA refers to it: "this Mac", "this computer"
    shell = "/bin/sh"
    player_name = "Spotify"  # what the music tools control

    def __init__(self) -> None:
        self._caps: set[str] | None = None

    # ---- capabilities ------------------------------------------------------
    def detect_capabilities(self) -> set[str]:
        return set()

    @property
    def capabilities(self) -> set[str]:
        if self._caps is None:
            self._caps = self.detect_capabilities()
        return self._caps

    def has(self, cap: str) -> bool:
        return cap in self.capabilities

    def info(self) -> dict:
        return {"kind": self.kind, "os": self.os_name, "device": self.device,
                "capabilities": sorted(self.capabilities)}

    # ---- audio ---------------------------------------------------------------
    def get_audio_status(self) -> dict:
        return {"volume": 0, "muted": False}

    def set_volume(self, level: int) -> str:
        raise NotImplementedError

    def set_mute(self, muted: bool) -> str:
        raise NotImplementedError

    def adjust_volume(self, delta: int) -> str:
        cur = self.get_audio_status()["volume"]
        return self.set_volume(max(0, min(100, cur + int(delta))))

    # ---- music ---------------------------------------------------------------
    def now_playing(self) -> dict:
        return nothing_playing()

    def _media_command(self, action: str) -> str | None:
        """Send play/pause/toggle/next/previous. Returns an error message, or None when it worked."""
        raise NotImplementedError

    def media_control(self, action: str) -> str:
        act = action.strip().lower()
        if act in STATUS_ACTIONS:
            info = self.now_playing()
            if not info["running"]:
                return f"{self.player_name} is not running."
            if not info["track"]:
                return f"{self.player_name} is open, nothing is playing."
            state = "Playing" if info["playing"] else "Paused"
            return f"{state}: “{info['track']}” by {info['artist']}."
        canonical = MEDIA_ACTIONS.get(act)
        if not canonical:
            return f"Unknown music action '{action}'. Use play, pause, toggle, next, previous, or status."
        error = self._media_command(canonical)
        if error:
            return error
        time.sleep(0.15)
        info = self.now_playing()
        if info["track"]:
            state = "Playing" if info["playing"] else "Paused"
            return f"Done. {state}: “{info['track']}” by {info['artist']}."
        return f"Done ({act})."

    def media_play(self, query: str) -> str:
        raise NotImplementedError

    # ---- apps & desktop ----------------------------------------------------
    def open_app(self, name: str) -> str:
        raise NotImplementedError

    def open_url(self, url: str) -> str:
        raise NotImplementedError

    def quit_app(self, name: str) -> str:
        raise NotImplementedError

    def notify(self, title: str, message: str) -> str:
        return "Notifications aren't available on this computer."

    def add_reminder(self, title: str, due_minutes: int | None = None) -> str:
        raise NotImplementedError

    def set_dark_mode(self, enabled: bool) -> str:
        raise NotImplementedError

    def get_clipboard(self) -> str:
        raise NotImplementedError

    def set_clipboard(self, text: str) -> str:
        raise NotImplementedError

    def take_screenshot(self, filename: str | None = None) -> str:
        raise NotImplementedError

    def capture_screen(self, max_edge: int) -> bytes:
        """A JPEG of the main display, scaled so its longest side is at most `max_edge`."""
        raise ScreenUnavailable("this computer can't capture its screen")

    def lock_screen(self) -> str:
        raise NotImplementedError

    # ---- voice & stats -------------------------------------------------------
    def speak_command(self, voice: str, text: str) -> list[str] | None:
        """The command that reads `text` aloud with the built-in voice, or None if there isn't one."""
        return None

    @property
    def voice_label(self) -> str:
        return "no system voice"

    def stats(self) -> dict:
        """Extra, OS-specific readings for system_status and the dashboard (GPU, temperatures…)."""
        return {}


# ---- timers --------------------------------------------------------------------
@dataclass
class ActiveTimer:
    id: int
    label: str
    ends_at: float
    timer: threading.Timer


class TimerManager:
    """Thread-safe background timers; `on_done(label, message)` runs when one finishes."""

    def __init__(self, on_done: Callable[[str, str | None], object] | None = None) -> None:
        self._lock = threading.Lock()
        self._seq = 1
        self._timers: dict[int, ActiveTimer] = {}
        self.on_done = on_done

    def add(self, seconds: int, label: str = "Timer", message: str | None = None) -> dict:
        secs = max(1, min(86_400, int(seconds)))
        clean_label = label.strip() or "Timer"
        with self._lock:
            tid = self._seq
            self._seq += 1
            ends_at = time.time() + secs
            t = threading.Timer(secs, self._fire, args=(tid, clean_label, message))
            t.daemon = True
            self._timers[tid] = ActiveTimer(id=tid, label=clean_label, ends_at=ends_at, timer=t)
            t.start()
        return {"id": tid, "label": clean_label, "seconds": secs, "ends_at": ends_at}

    def _fire(self, tid: int, label: str, message: str | None = None) -> None:
        with self._lock:
            self._timers.pop(tid, None)
        if self.on_done:
            self.on_done(label, message)

    def list_active(self) -> list[dict]:
        now = time.time()
        with self._lock:
            out = [{"id": t.id, "label": t.label, "remaining_seconds": max(0, int(round(t.ends_at - now))),
                    "ends_at": t.ends_at} for t in self._timers.values()]
        return sorted(out, key=lambda x: x["ends_at"])

    def cancel(self, tid: int) -> bool:
        with self._lock:
            item = self._timers.pop(tid, None)
        if item is None:
            return False
        item.timer.cancel()
        return True
