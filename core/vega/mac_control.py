"""macOS native control engine: audio, Spotify/media, timers, reminders, display & system actions."""

from __future__ import annotations

import datetime
import re
import subprocess
import threading
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path


def _escape_applescript(value: str) -> str:
    """Safely escape a string literal for embedding inside AppleScript double quotes."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def _osascript(script: str, timeout: int = 8) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _is_app_running(app_name: str) -> bool:
    escaped = _escape_applescript(app_name)
    r = _osascript(f'application "{escaped}" is running', timeout=4)
    return r.returncode == 0 and r.stdout.strip().lower() == "true"


# ---- Audio & Volume --------------------------------------------------------

def get_audio_status() -> dict:
    r = _osascript("get volume settings", timeout=4)
    if r.returncode != 0:
        return {"volume": 0, "muted": False}
    out = r.stdout.strip()
    vol_m = re.search(r"output volume:(\d+)", out)
    mute_m = re.search(r"output muted:(true|false)", out, re.IGNORECASE)
    return {
        "volume": int(vol_m.group(1)) if vol_m else 0,
        "muted": (mute_m.group(1).lower() == "true") if mute_m else False,
    }


def set_volume(level: int) -> str:
    clamped = max(0, min(100, int(level)))
    if clamped > 0:
        _osascript(f"set volume output volume {clamped} without output muted")
    else:
        _osascript("set volume output volume 0 with output muted")
    return f"Volume set to {clamped}%."


def adjust_volume(delta: int) -> str:
    cur = get_audio_status()["volume"]
    target = max(0, min(100, cur + int(delta)))
    return set_volume(target)


def set_mute(muted: bool) -> str:
    flag = "with" if muted else "without"
    _osascript(f"set volume {flag} output muted")
    status = get_audio_status()
    return "Mac muted." if muted else f"Mac unmuted (volume {status['volume']}%)."


# ---- Spotify & Media -------------------------------------------------------

def spotify_now_playing() -> dict:
    if not _is_app_running("Spotify"):
        return {
            "running": False,
            "playing": False,
            "track": "",
            "artist": "",
            "album": "",
        }
    script = (
        'tell application "Spotify"\n'
        '  set st to player state as string\n'
        '  if st is "stopped" then\n'
        '    return "stopped|||"\n'
        '  end if\n'
        '  set tName to name of current track\n'
        '  set tArtist to artist of current track\n'
        '  set tAlbum to album of current track\n'
        '  return st & "|||" & tName & "|||" & tArtist & "|||" & tAlbum\n'
        'end tell'
    )
    r = _osascript(script, timeout=4)
    if r.returncode != 0 or "|||" not in r.stdout:
        return {"running": True, "playing": False, "track": "", "artist": "", "album": ""}
    parts = r.stdout.strip().split("|||")
    state = parts[0].strip().lower() if len(parts) > 0 else "stopped"
    track = parts[1].strip() if len(parts) > 1 else ""
    artist = parts[2].strip() if len(parts) > 2 else ""
    album = parts[3].strip() if len(parts) > 3 else ""
    return {
        "running": True,
        "playing": state == "playing",
        "track": track,
        "artist": artist,
        "album": album,
    }


def spotify_control(action: str) -> str:
    act = action.strip().lower()
    if act in {"status", "now", "now_playing", "current"}:
        info = spotify_now_playing()
        if not info["running"]:
            return "Spotify is not running."
        if not info["track"]:
            return "Spotify is open, nothing is playing."
        state = "Playing" if info["playing"] else "Paused"
        return f"{state}: “{info['track']}” by {info['artist']}."

    # Launch Spotify automatically if user asks to play and it isn't open yet
    if not _is_app_running("Spotify"):
        if act in {"play", "resume", "toggle"}:
            subprocess.run(["open", "-a", "Spotify"], capture_output=True, text=True, timeout=8)
            time.sleep(1.2)
        else:
            return "Spotify is not running."

    cmd_map = {
        "play": "play",
        "resume": "play",
        "pause": "pause",
        "stop": "pause",
        "toggle": "playpause",
        "playpause": "playpause",
        "next": "next track",
        "skip": "next track",
        "previous": "previous track",
        "prev": "previous track",
        "back": "previous track",
    }
    apple_cmd = cmd_map.get(act)
    if not apple_cmd:
        return f"Unknown Spotify action '{action}'. Use play, pause, toggle, next, previous, or status."

    r = _osascript(f'tell application "Spotify" to {apple_cmd}', timeout=6)
    if r.returncode != 0:
        return f"Spotify error: {r.stderr.strip() or 'could not control Spotify'}."

    time.sleep(0.15)
    info = spotify_now_playing()
    if info["track"]:
        state = "Playing" if info["playing"] else "Paused"
        return f"Done. {state}: “{info['track']}” by {info['artist']}."
    return f"Done ({act})."


def parse_spotify_uri(query: str) -> str | None:
    """Convert a Spotify URL or URI into a canonical `spotify:<type>:<id>` URI if present."""
    q = query.strip()
    if re.match(r"^spotify:(track|album|playlist|artist|episode|show):[A-Za-z0-9]+$", q):
        return q
    m = re.search(r"open\.spotify\.com/(track|album|playlist|artist|episode|show)/([A-Za-z0-9]+)", q)
    if m:
        return f"spotify:{m.group(1)}:{m.group(2)}"
    return None


def spotify_play(query: str) -> str:
    """Play a Spotify URI/URL directly, or open Spotify search for a song/artist/playlist."""
    cleaned = query.strip()
    if not cleaned:
        return spotify_control("play")

    if not _is_app_running("Spotify"):
        subprocess.run(["open", "-a", "Spotify"], capture_output=True, text=True, timeout=8)
        time.sleep(1.2)

    uri = parse_spotify_uri(cleaned)
    if uri:
        escaped = _escape_applescript(uri)
        r = _osascript(f'tell application "Spotify" to play track "{escaped}"', timeout=6)
        if r.returncode == 0:
            time.sleep(0.25)
            info = spotify_now_playing()
            if info["track"]:
                return f"Playing “{info['track']}” by {info['artist']} on Spotify."
            return f"Playing {uri} on Spotify."
        return f"Could not play URI on Spotify: {r.stderr.strip()}"

    encoded = urllib.parse.quote(cleaned)
    subprocess.run(["open", f"spotify:search:{encoded}"], capture_output=True, text=True, timeout=8)
    return f"Opened Spotify search for “{cleaned}”."


# ---- Timers & Native Notifications -----------------------------------------

@dataclass
class ActiveTimer:
    id: int
    label: str
    ends_at: float
    timer: threading.Timer


class TimerManager:
    """Thread-safe background timer registry that fires native macOS notifications."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq = 1
        self._timers: dict[int, ActiveTimer] = {}

    def add(self, seconds: int, label: str = "Timer") -> dict:
        secs = max(1, min(86_400, int(seconds)))
        clean_label = label.strip() or "Timer"
        with self._lock:
            tid = self._seq
            self._seq += 1
            ends_at = time.time() + secs
            t = threading.Timer(secs, self._fire, args=(tid, clean_label))
            t.daemon = True
            self._timers[tid] = ActiveTimer(id=tid, label=clean_label, ends_at=ends_at, timer=t)
            t.start()
        return {"id": tid, "label": clean_label, "seconds": secs, "ends_at": ends_at}

    def _fire(self, tid: int, label: str) -> None:
        with self._lock:
            self._timers.pop(tid, None)
        notify("VEGA Timer Done", f"{label} has finished.", sound="Glass")

    def list_active(self) -> list[dict]:
        now = time.time()
        with self._lock:
            out = []
            for item in self._timers.values():
                rem = max(0, int(round(item.ends_at - now)))
                out.append({"id": item.id, "label": item.label, "remaining_seconds": rem, "ends_at": item.ends_at})
            return sorted(out, key=lambda x: x["ends_at"])

    def cancel(self, tid: int) -> bool:
        with self._lock:
            item = self._timers.pop(tid, None)
            if item is None:
                return False
            item.timer.cancel()
            return True


timers = TimerManager()


def notify(title: str, message: str, sound: str = "Glass") -> str:
    t = _escape_applescript(title)
    m = _escape_applescript(message)
    s = _escape_applescript(sound)
    script = f'display notification "{m}" with title "{t}" sound name "{s}"'
    r = _osascript(script, timeout=5)
    return "Notification sent." if r.returncode == 0 else f"Notification failed: {r.stderr.strip()}"


# ---- Apple Reminders -------------------------------------------------------

def add_reminder(title: str, due_minutes: int | None = None) -> str:
    clean = _escape_applescript(title.strip())
    if not clean:
        return "Reminder title cannot be empty."
    if due_minutes is not None and due_minutes > 0:
        mins = int(due_minutes)
        script = (
            f'set dueDate to (current date) + ({mins} * 60)\n'
            'tell application "Reminders"\n'
            f'  make new reminder with properties {{name:"{clean}", due date:dueDate}}\n'
            'end tell'
        )
    else:
        script = (
            'tell application "Reminders"\n'
            f'  make new reminder with properties {{name:"{clean}"}}\n'
            'end tell'
        )
    r = _osascript(script, timeout=8)
    if r.returncode == 0:
        suffix = f" (due in {due_minutes} min)" if due_minutes else ""
        return f"Added Apple Reminder: “{title.strip()}”{suffix}."
    return f"Could not create Apple Reminder: {r.stderr.strip()}"


# ---- System & Productivity Controls ----------------------------------------

def quit_app(name: str) -> str:
    escaped = _escape_applescript(name.strip())
    r = _osascript(f'tell application "{escaped}" to quit', timeout=6)
    return f"Quit {name}." if r.returncode == 0 else f"Could not quit {name}: {r.stderr.strip()}"


def set_dark_mode(enabled: bool) -> str:
    val = "true" if enabled else "false"
    r = _osascript(
        f'tell application "System Events" to tell appearance preferences to set dark mode to {val}',
        timeout=5,
    )
    if r.returncode == 0:
        return f"Switched macOS to {'Dark' if enabled else 'Light'} mode."
    return f"Could not toggle appearance: {r.stderr.strip()}"


def get_clipboard() -> str:
    r = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=4)
    text = r.stdout
    if not text:
        return "(clipboard is empty)"
    return text[:4000]


def set_clipboard(text: str) -> str:
    subprocess.run(["pbcopy"], input=text, text=True, capture_output=True, timeout=4)
    return f"Copied {len(text)} characters to clipboard."


def take_screenshot(filename: str | None = None) -> str:
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", filename.strip()) if filename else f"VEGA-Screenshot-{stamp}.png"
    if not safe_name.endswith(".png"):
        safe_name += ".png"
    dest = Path.home() / "Desktop" / safe_name
    r = subprocess.run(["screencapture", "-x", str(dest)], capture_output=True, text=True, timeout=8)
    return f"Saved screenshot to {dest}." if r.returncode == 0 else f"Screenshot failed: {r.stderr.strip()}"


def lock_screen() -> str:
    r = subprocess.run(["pmset", "displaysleepnow"], capture_output=True, text=True, timeout=5)
    return "Screen locked / display put to sleep." if r.returncode == 0 else f"Could not lock screen: {r.stderr.strip()}"


def media_snapshot() -> dict:
    return {
        "audio": get_audio_status(),
        "spotify": spotify_now_playing(),
        "timers": timers.list_active(),
    }
