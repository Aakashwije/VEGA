"""macOS: AppleScript for audio, Spotify, Reminders and appearance; the built-in command-line tools for the rest."""

from __future__ import annotations

import datetime
import platform
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

import psutil

from . import base
from .base import Host, ScreenUnavailable, nothing_playing, parse_spotify_uri

PREFLIGHT_JXA = """
ObjC.import('CoreGraphics');
ObjC.bindFunction('CGPreflightScreenCaptureAccess', ['bool', []]);
ObjC.bindFunction('CGRequestScreenCaptureAccess', ['bool', []]);
function run(argv) {
  if ($.CGPreflightScreenCaptureAccess()) return 'granted';
  if (argv[0] === '1') $.CGRequestScreenCaptureAccess();
  return 'denied';
}
"""


def escape_applescript(value: str) -> str:
    """Safely escape a string literal for embedding inside AppleScript double quotes."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def osascript(script: str, timeout: int = 8) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)


class MacHost(Host):
    kind = "mac"
    device = "Mac"
    player_name = "Spotify"

    def __init__(self) -> None:
        super().__init__()
        self.os_name = f"macOS {platform.mac_ver()[0]}".strip()
        self.shell = shutil.which("zsh") or "/bin/sh"

    def detect_capabilities(self) -> set[str]:
        return {base.AUDIO, base.MEDIA, base.APPS, base.NOTIFY, base.REMINDERS, base.DARK_MODE,
                base.CLIPBOARD, base.SCREENSHOT, base.SCREEN_VISION, base.LOCK, base.CALENDAR}

    def _is_app_running(self, app_name: str) -> bool:
        r = osascript(f'application "{escape_applescript(app_name)}" is running', timeout=4)
        return r.returncode == 0 and r.stdout.strip().lower() == "true"

    # ---- audio ---------------------------------------------------------------
    def get_audio_status(self) -> dict:
        r = osascript("get volume settings", timeout=4)
        if r.returncode != 0:
            return {"volume": 0, "muted": False}
        out = r.stdout.strip()
        vol_m = re.search(r"output volume:(\d+)", out)
        mute_m = re.search(r"output muted:(true|false)", out, re.IGNORECASE)
        return {
            "volume": int(vol_m.group(1)) if vol_m else 0,
            "muted": (mute_m.group(1).lower() == "true") if mute_m else False,
        }

    def set_volume(self, level: int) -> str:
        clamped = max(0, min(100, int(level)))
        if clamped > 0:
            osascript(f"set volume output volume {clamped} without output muted")
        else:
            osascript("set volume output volume 0 with output muted")
        return f"Volume set to {clamped}%."

    def set_mute(self, muted: bool) -> str:
        osascript(f"set volume {'with' if muted else 'without'} output muted")
        return "Mac muted." if muted else f"Mac unmuted (volume {self.get_audio_status()['volume']}%)."

    # ---- Spotify ---------------------------------------------------------------
    def now_playing(self) -> dict:
        if not self._is_app_running("Spotify"):
            return nothing_playing(player="Spotify")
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
        r = osascript(script, timeout=4)
        if r.returncode != 0 or "|||" not in r.stdout:
            return nothing_playing(running=True, player="Spotify")
        parts = [p.strip() for p in r.stdout.strip().split("|||")] + ["", "", ""]
        return {"running": True, "playing": parts[0].lower() == "playing", "track": parts[1],
                "artist": parts[2], "album": parts[3], "player": "Spotify"}

    def _launch_spotify(self) -> None:
        subprocess.run(["open", "-a", "Spotify"], capture_output=True, text=True, timeout=8)
        time.sleep(1.2)

    def _media_command(self, action: str) -> str | None:
        if not self._is_app_running("Spotify"):
            if action not in {"play", "toggle"}:
                return "Spotify is not running."
            self._launch_spotify()
        apple_cmd = {"play": "play", "pause": "pause", "toggle": "playpause",
                     "next": "next track", "previous": "previous track"}[action]
        r = osascript(f'tell application "Spotify" to {apple_cmd}', timeout=6)
        if r.returncode != 0:
            return f"Spotify error: {r.stderr.strip() or 'could not control Spotify'}."
        return None

    def media_play(self, query: str) -> str:
        cleaned = query.strip()
        if not cleaned:
            return self.media_control("play")
        if not self._is_app_running("Spotify"):
            self._launch_spotify()
        uri = parse_spotify_uri(cleaned)
        if uri:
            r = osascript(f'tell application "Spotify" to play track "{escape_applescript(uri)}"', timeout=6)
            if r.returncode == 0:
                time.sleep(0.25)
                info = self.now_playing()
                if info["track"]:
                    return f"Playing “{info['track']}” by {info['artist']} on Spotify."
                return f"Playing {uri} on Spotify."
            return f"Could not play URI on Spotify: {r.stderr.strip()}"
        encoded = urllib.parse.quote(cleaned)
        subprocess.run(["open", f"spotify:search:{encoded}"], capture_output=True, text=True, timeout=8)
        return f"Opened Spotify search for “{cleaned}”."

    # ---- apps & desktop ----------------------------------------------------
    def open_app(self, name: str) -> str:
        r = base.run(["open", "-a", name], timeout=15)
        return f"Opened {name}." if r.returncode == 0 else f"Could not open {name}: {r.stderr.strip()}"

    def open_url(self, url: str) -> str:
        base.run(["open", url], timeout=15)
        return f"Opened {url}."

    def quit_app(self, name: str) -> str:
        r = osascript(f'tell application "{escape_applescript(name.strip())}" to quit', timeout=6)
        return f"Quit {name}." if r.returncode == 0 else f"Could not quit {name}: {r.stderr.strip()}"

    def notify(self, title: str, message: str) -> str:
        t, m = escape_applescript(title), escape_applescript(message)
        r = osascript(f'display notification "{m}" with title "{t}" sound name "Glass"', timeout=5)
        return "Notification sent." if r.returncode == 0 else f"Notification failed: {r.stderr.strip()}"

    def add_reminder(self, title: str, due_minutes: int | None = None) -> str:
        clean = escape_applescript(title.strip())
        if not clean:
            return "Reminder title cannot be empty."
        if due_minutes is not None and due_minutes > 0:
            script = (
                f'set dueDate to (current date) + ({int(due_minutes)} * 60)\n'
                'tell application "Reminders"\n'
                f'  make new reminder with properties {{name:"{clean}", due date:dueDate}}\n'
                'end tell'
            )
        else:
            script = ('tell application "Reminders"\n'
                      f'  make new reminder with properties {{name:"{clean}"}}\n'
                      'end tell')
        r = osascript(script, timeout=8)
        if r.returncode == 0:
            suffix = f" (due in {due_minutes} min)" if due_minutes else ""
            return f"Added Apple Reminder: “{title.strip()}”{suffix}."
        return f"Could not create Apple Reminder: {r.stderr.strip()}"

    def set_dark_mode(self, enabled: bool) -> str:
        val = "true" if enabled else "false"
        r = osascript(f'tell application "System Events" to tell appearance preferences to set dark mode to {val}',
                      timeout=5)
        if r.returncode == 0:
            return f"Switched macOS to {'Dark' if enabled else 'Light'} mode."
        return f"Could not toggle appearance: {r.stderr.strip()}"

    def get_clipboard(self) -> str:
        text = base.run(["pbpaste"], timeout=4).stdout
        return text[:4000] if text else "(clipboard is empty)"

    def set_clipboard(self, text: str) -> str:
        subprocess.run(["pbcopy"], input=text, text=True, capture_output=True, timeout=4)
        return f"Copied {len(text)} characters to clipboard."

    def take_screenshot(self, filename: str | None = None) -> str:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename.strip()) if filename else f"VEGA-Screenshot-{stamp}.png"
        if not safe.endswith(".png"):
            safe += ".png"
        dest = Path.home() / "Desktop" / safe
        r = base.run(["screencapture", "-x", str(dest)])
        return f"Saved screenshot to {dest}." if r.returncode == 0 else f"Screenshot failed: {r.stderr.strip()}"

    def screen_access(self, request: bool = False) -> bool:
        """Whether Screen Recording is allowed. With `request`, macOS shows its prompt (once)."""
        r = subprocess.run(["osascript", "-l", "JavaScript", "-e", PREFLIGHT_JXA, "1" if request else "0"],
                           capture_output=True, text=True, timeout=15)
        return r.stdout.strip() == "granted"

    def capture_screen(self, max_edge: int) -> bytes:
        if not self.screen_access(request=True):
            raise ScreenUnavailable(
                "Screen Recording isn't allowed. Turn on VEGA under System Settings › "
                "Privacy & Security › Screen & System Audio Recording, then ask again")
        with tempfile.TemporaryDirectory(prefix="vega-screen-") as d:
            shot = Path(d) / "screen.jpg"
            # -x: no shutter sound · -m: main display only
            r = subprocess.run(["screencapture", "-x", "-m", "-t", "jpg", str(shot)],
                               capture_output=True, text=True, timeout=15)
            if r.returncode != 0 or not shot.exists():
                raise ScreenUnavailable(f"the screenshot failed ({r.stderr.strip() or r.returncode})")
            subprocess.run(["sips", "-Z", str(max_edge), str(shot)], capture_output=True, timeout=15)
            return shot.read_bytes()

    def lock_screen(self) -> str:
        r = base.run(["pmset", "displaysleepnow"], timeout=5)
        return "Screen locked / display put to sleep." if r.returncode == 0 else f"Could not lock screen: {r.stderr.strip()}"

    # ---- voice & stats -------------------------------------------------------
    def speak_command(self, voice: str, text: str) -> list[str] | None:
        return ["say", "-v", voice, "-r", "190", text]

    @property
    def voice_label(self) -> str:
        return "macOS"

    def stats(self) -> dict:
        batt = psutil.sensors_battery()
        return {"battery": {"percent": batt.percent, "plugged": batt.power_plugged} if batt else None}
