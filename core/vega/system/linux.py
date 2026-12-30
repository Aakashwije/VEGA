"""Ubuntu and other Linux desktops: freedesktop tools, chosen by what's installed.

Every action tries the tools that fit (PipeWire, then PulseAudio, then ALSA for
volume; Wayland, then X11 tools for the clipboard and screenshots, and so on),
so the same code works on a stock Ubuntu desktop, a Jetson running JetPack, or
a headless box with only a USB speaker.
"""

from __future__ import annotations

import datetime
import io
import os
import re
import shlex
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

import psutil

from . import base
from .base import Host, ScreenUnavailable, nothing_playing, parse_spotify_uri, which

# Never quit these, whatever the request says: they'd take the desktop (or VEGA) down with them.
PROTECTED = {"systemd", "gnome-shell", "xorg", "xwayland", "gdm", "gdm3", "pipewire", "wireplumber",
             "pulseaudio", "dbus-daemon", "dbus-broker", "ollama", "sshd", "login", "sudo", "init",
             "python", "python3", "bash", "sh", "zsh", "vega"}


def has_display() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY"))


def is_wayland() -> bool:
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"


def os_release() -> str:
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith("PRETTY_NAME="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "Linux"


def spawn(cmd: list[str]) -> None:
    """Start a desktop app and let it run on its own (it mustn't hold our pipes or die with us)."""
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,  # nosec B603
                     stderr=subprocess.DEVNULL, start_new_session=True)


def quiet(cmd: list[str], timeout: float = 10, **kw) -> int:
    """Run a command whose output we don't need. DEVNULL rather than pipes: tools such as
    xclip and gtk-launch leave a child running, which would hold a pipe open until it exits."""
    try:
        return subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,  # nosec B603
                              timeout=timeout, **kw).returncode
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 1


# ---- desktop entries (.desktop files): how Linux knows its apps --------------------
def application_dirs() -> list[Path]:
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    data_dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [data_home] + [Path(d) for d in data_dirs.split(":") if d]
    dirs += [Path("/var/lib/snapd/desktop"), Path("/var/lib/flatpak/exports/share"),
             data_home / "flatpak/exports/share"]
    out: list[Path] = []
    for d in dirs:
        apps = d / "applications"
        if apps not in out:
            out.append(apps)
    return out


def parse_desktop_file(path: Path) -> dict[str, str]:
    """The [Desktop Entry] section's keys (unlocalized ones only)."""
    entry: dict[str, str] = {}
    in_main = False
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return entry
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_main = line == "[Desktop Entry]"
            continue
        if in_main and "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            key = key.strip()
            if "[" not in key:
                entry.setdefault(key, value.strip())
    return entry


def desktop_entries(dirs: list[Path] | None = None) -> list[dict[str, str]]:
    seen: set[str] = set()
    out = []
    for d in dirs or application_dirs():
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.desktop")):
            if path.name in seen:  # earlier dirs win, as in the freedesktop spec
                continue
            seen.add(path.name)
            e = parse_desktop_file(path)
            if e.get("Type", "Application") != "Application" or e.get("Hidden") == "true":
                continue
            if e.get("NoDisplay") == "true" or not e.get("Name"):
                continue
            e["_id"] = path.stem
            e["_path"] = str(path)
            out.append(e)
    return out


def find_app(name: str, entries: list[dict[str, str]] | None = None) -> dict[str, str] | None:
    """The installed app that best matches what the user called it."""
    want = name.strip().lower()
    if not want:
        return None
    best, best_score = None, 0
    for e in entries if entries is not None else desktop_entries():
        app = e["Name"].lower()
        ident = e["_id"].lower()
        generic = e.get("GenericName", "").lower()
        keywords = [k.strip().lower() for k in e.get("Keywords", "").split(";") if k.strip()]
        if want == app:
            score = 100
        elif want == ident or want == ident.rsplit(".", 1)[-1]:
            score = 90
        elif app.startswith(want):
            score = 70
        elif want == generic:
            score = 60
        elif want in keywords:
            score = 50
        elif want in app:
            score = 40
        else:
            continue
        if score > best_score:
            best, best_score = e, score
    return best


def exec_argv(entry: dict[str, str]) -> list[str]:
    """The Exec line as an argv, without the %f/%U-style placeholders."""
    try:
        parts = shlex.split(entry.get("Exec", ""))
    except ValueError:
        return []
    return [p for p in parts if not re.fullmatch(r"%[a-zA-Z]", p)]


def process_names(entry: dict[str, str] | None, name: str) -> set[str]:
    names = {name.strip().lower()}
    if entry:
        names.add(entry["_id"].lower().rsplit(".", 1)[-1])
        if argv := exec_argv(entry):
            names.add(Path(argv[0]).name.lower())
        if wm := entry.get("StartupWMClass"):
            names.add(wm.lower())
    return {n for n in names if n and n not in PROTECTED}


class LinuxHost(Host):
    kind = "linux"
    device = "computer"

    def __init__(self) -> None:
        super().__init__()
        self.os_name = os_release()
        self.shell = "/bin/bash" if Path("/bin/bash").exists() else "/bin/sh"
        self.player_name = "Spotify" if self._spotify_app() else "the music player"

    def detect_capabilities(self) -> set[str]:
        caps = set()
        if which("wpctl", "pactl", "amixer"):
            caps.add(base.AUDIO)
        if which("playerctl"):
            caps.add(base.MEDIA)
        if which("notify-send"):
            caps.add(base.NOTIFY)
        if has_display():
            if which("xdg-open", "gio"):
                caps.add(base.APPS)
            if which("gsettings"):
                caps.add(base.DARK_MODE)
            if self._clipboard_tools():
                caps.add(base.CLIPBOARD)
            if self._screenshot_tools():
                caps.add(base.SCREENSHOT)
                try:
                    import PIL.Image  # noqa: F401  (scales screenshots for the vision model)

                    caps.add(base.SCREEN_VISION)
                except ImportError:
                    pass
            if which("loginctl", "xdg-screensaver", "dbus-send"):
                caps.add(base.LOCK)
        return caps

    # ---- audio: PipeWire (wpctl), PulseAudio (pactl) or ALSA (amixer) ---------------
    def get_audio_status(self) -> dict:
        tool = which("wpctl", "pactl", "amixer")
        try:
            if tool == "wpctl":
                out = base.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout=4).stdout
                m = re.search(r"Volume:\s*([\d.]+)", out)
                return {"volume": round(float(m.group(1)) * 100) if m else 0, "muted": "MUTED" in out}
            if tool == "pactl":
                vol = base.run(["pactl", "get-sink-volume", "@DEFAULT_SINK@"], timeout=4).stdout
                mute = base.run(["pactl", "get-sink-mute", "@DEFAULT_SINK@"], timeout=4).stdout
                m = re.search(r"(\d+)%", vol)
                return {"volume": int(m.group(1)) if m else 0, "muted": "yes" in mute.lower()}
            if tool == "amixer":
                out = base.run(["amixer", "-M", "get", "Master"], timeout=4).stdout
                m = re.search(r"\[(\d+)%\]", out)
                return {"volume": int(m.group(1)) if m else 0, "muted": "[off]" in out}
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass
        return {"volume": 0, "muted": False}

    def _set_mute_raw(self, muted: bool) -> int:
        flag = "1" if muted else "0"
        tool = which("wpctl", "pactl", "amixer")
        if tool == "wpctl":
            return quiet(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", flag], timeout=4)
        if tool == "pactl":
            return quiet(["pactl", "set-sink-mute", "@DEFAULT_SINK@", flag], timeout=4)
        if tool == "amixer":
            return quiet(["amixer", "-q", "set", "Master", "mute" if muted else "unmute"], timeout=4)
        return 1

    def set_volume(self, level: int) -> str:
        clamped = max(0, min(100, int(level)))
        tool = which("wpctl", "pactl", "amixer")
        if tool == "wpctl":
            code = quiet(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{clamped}%"], timeout=4)
        elif tool == "pactl":
            code = quiet(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{clamped}%"], timeout=4)
        elif tool == "amixer":
            code = quiet(["amixer", "-q", "-M", "set", "Master", f"{clamped}%"], timeout=4)
        else:
            return "There's no volume control on this computer (install pipewire, pulseaudio or alsa-utils)."
        if code != 0:
            return "Couldn't change the volume: no output device answered."
        self._set_mute_raw(clamped == 0)
        return f"Volume set to {clamped}%."

    def set_mute(self, muted: bool) -> str:
        if self._set_mute_raw(muted) != 0:
            return "Couldn't change the mute: no output device answered."
        return "Muted." if muted else f"Unmuted (volume {self.get_audio_status()['volume']}%)."

    # ---- music: anything that speaks MPRIS, through playerctl ------------------------
    def _spotify_app(self) -> str | None:
        """How to start the Spotify desktop app, if it's installed (there's none for ARM64)."""
        if which("spotify"):
            return "spotify"
        for d in application_dirs():
            if (d / "com.spotify.Client.desktop").exists():
                return "flatpak"
        return None

    def _players(self) -> list[str]:
        if not which("playerctl"):
            return []
        r = base.run(["playerctl", "-l"], timeout=4)
        return [p.strip() for p in r.stdout.splitlines() if p.strip()] if r.returncode == 0 else []

    def _player_args(self) -> list[str] | None:
        """playerctl's -p for the player to control: Spotify if it's open, else whatever is playing."""
        players = self._players()
        if not players:
            return None
        spotify = [p for p in players if p.split(".")[0] == "spotify"]
        return ["-p", spotify[0]] if spotify else []

    def now_playing(self) -> dict:
        args = self._player_args()
        if args is None:
            return nothing_playing(player=self.player_name)
        fmt = "{{status}}|||{{title}}|||{{artist}}|||{{album}}|||{{playerName}}"
        r = base.run(["playerctl", *args, "metadata", "--format", fmt], timeout=4)
        if r.returncode != 0 or "|||" not in r.stdout:
            return nothing_playing(running=True, player=self.player_name)
        parts = [p.strip() for p in r.stdout.strip().split("|||")] + ["", "", "", ""]
        player = parts[4].capitalize() if parts[4] else self.player_name
        return {"running": True, "playing": parts[0].lower() == "playing", "track": parts[1],
                "artist": parts[2], "album": parts[3], "player": player}

    def _launch_spotify(self) -> bool:
        app = self._spotify_app()
        if not app:
            return False
        spawn(["spotify"] if app == "spotify" else ["flatpak", "run", "com.spotify.Client"])
        for _ in range(20):  # it takes a moment to appear on the bus
            time.sleep(0.4)
            if self._player_args():
                return True
        return False

    def _media_command(self, action: str) -> str | None:
        if not which("playerctl"):
            return "Music control needs playerctl (sudo apt install playerctl)."
        args = self._player_args()
        if args is None:
            if action not in {"play", "toggle"} or not self._launch_spotify():
                return "Nothing is playing. Open a music player first, or ask me to play something."
            args = self._player_args() or []
        cmd = {"play": "play", "pause": "pause", "toggle": "play-pause",
               "next": "next", "previous": "previous"}[action]
        r = base.run(["playerctl", *args, cmd], timeout=6)
        if r.returncode != 0:
            return f"The music player didn't respond: {r.stderr.strip() or 'no player'}."
        return None

    def media_play(self, query: str) -> str:
        cleaned = query.strip()
        if not cleaned:
            return self.media_control("play")
        uri = parse_spotify_uri(cleaned)
        app = self._spotify_app()
        if uri:
            args = self._player_args()
            if app and args and args[1].startswith("spotify"):
                if base.run(["playerctl", *args, "open", uri], timeout=6).returncode == 0:
                    return f"Playing {uri} on Spotify."
            if app:
                self.open_url(uri)
                return f"Opened {uri} in Spotify."
            _, kind, ident = uri.split(":")
            self.open_url(f"https://open.spotify.com/{kind}/{ident}")
            return "Opened it in the Spotify web player."
        encoded = urllib.parse.quote(cleaned)
        if app:
            self.open_url(f"spotify:search:{encoded}")
            return f"Opened Spotify search for “{cleaned}”."
        self.open_url(f"https://open.spotify.com/search/{encoded}")
        return f"Opened the Spotify web player searching for “{cleaned}”."

    # ---- apps ------------------------------------------------------------------
    def open_app(self, name: str) -> str:
        entry = find_app(name)
        if entry:
            label = entry["Name"]
            if which("gtk-launch") and quiet(["gtk-launch", entry["_id"]]) == 0:
                return f"Opened {label}."
            if which("gio") and quiet(["gio", "launch", entry["_path"]]) == 0:
                return f"Opened {label}."
            if argv := exec_argv(entry):
                spawn(argv)
                return f"Opened {label}."
        binary = which(name.strip(), name.strip().lower().replace(" ", "-"))
        if binary:
            spawn([binary])
            return f"Opened {name}."
        return f"Could not find an app called {name} on this computer."

    def open_url(self, url: str) -> str:
        opener = which("xdg-open", "gio")
        if not opener:
            return "There's no browser to open links with on this computer."
        spawn(["xdg-open", url] if opener == "xdg-open" else ["gio", "open", url])
        return f"Opened {url}."

    def quit_app(self, name: str) -> str:
        entry = find_app(name)
        names = process_names(entry, name)
        mine = {os.getpid(), os.getppid()}
        user = psutil.Process().username()
        victims = []
        for p in psutil.process_iter(["name", "username", "exe"]):
            try:
                if p.pid in mine or p.info["username"] != user:
                    continue
                pname = (p.info["name"] or "").lower()
                exe = Path(p.info["exe"] or "").name.lower()
                if pname in names or exe in names:
                    victims.append(p)
            except (psutil.Error, OSError):
                continue
        label = entry["Name"] if entry else name
        if not victims:
            return f"{label} isn't running."
        for p in victims:
            try:
                p.terminate()  # SIGTERM: apps save and close as when you quit them
            except psutil.Error:
                pass
        return f"Quit {label}."

    def notify(self, title: str, message: str) -> str:
        if not which("notify-send"):
            return "Notifications need notify-send (sudo apt install libnotify-bin)."
        code = quiet(["notify-send", "-a", "VEGA", "-i", "dialog-information", title, message], timeout=5)
        if which("canberra-gtk-play"):
            spawn(["canberra-gtk-play", "-i", "complete"])
        elif which("paplay") and Path("/usr/share/sounds/freedesktop/stereo/complete.oga").exists():
            spawn(["paplay", "/usr/share/sounds/freedesktop/stereo/complete.oga"])
        return "Notification sent." if code == 0 else "Notification failed: no notification service answered."

    # ---- desktop ------------------------------------------------------------------
    def set_dark_mode(self, enabled: bool) -> str:
        iface = "org.gnome.desktop.interface"
        ok = quiet(["gsettings", "set", iface, "color-scheme", "prefer-dark" if enabled else "default"]) == 0
        # Older apps follow the GTK theme instead: Yaru ↔ Yaru-dark, Adwaita ↔ Adwaita-dark.
        theme = base.run(["gsettings", "get", iface, "gtk-theme"], timeout=4).stdout.strip().strip("'")
        if theme:
            target = theme if theme.endswith("-dark") == enabled else (
                theme + "-dark" if enabled else theme.removesuffix("-dark"))
            themes = [Path("/usr/share/themes"), Path.home() / ".themes", Path.home() / ".local/share/themes"]
            if target != theme and any((d / target).is_dir() for d in themes):
                ok = quiet(["gsettings", "set", iface, "gtk-theme", target]) == 0 or ok
        if ok:
            return f"Switched to {'Dark' if enabled else 'Light'} mode."
        return "Could not change the appearance: this desktop doesn't use GNOME settings."

    def _clipboard_tools(self) -> tuple[list[str], list[str]] | None:
        """(paste, copy) commands for this session."""
        if is_wayland() and which("wl-paste") and which("wl-copy"):
            return ["wl-paste", "--no-newline"], ["wl-copy"]
        if which("xclip"):
            return ["xclip", "-selection", "clipboard", "-o"], ["xclip", "-selection", "clipboard"]
        if which("xsel"):
            return ["xsel", "--clipboard", "--output"], ["xsel", "--clipboard", "--input"]
        return None

    def get_clipboard(self) -> str:
        tools = self._clipboard_tools()
        if not tools:
            return "Clipboard access needs wl-clipboard or xclip (sudo apt install xclip)."
        r = base.run(tools[0], timeout=4)
        return r.stdout[:4000] if r.stdout else "(clipboard is empty)"

    def set_clipboard(self, text: str) -> str:
        tools = self._clipboard_tools()
        if not tools:
            return "Clipboard access needs wl-clipboard or xclip (sudo apt install xclip)."
        if quiet(tools[1], timeout=4, input=text.encode()) != 0:
            return "Couldn't copy to the clipboard."
        return f"Copied {len(text)} characters to clipboard."

    def _screenshot_tools(self) -> list[str]:
        order = (["grim", "gnome-screenshot", "spectacle"] if is_wayland()
                 else ["scrot", "import", "gnome-screenshot", "spectacle", "grim"])
        return [t for t in order if which(t)]

    def _capture_to(self, dest: Path) -> str | None:
        """Save the screen as PNG at `dest`; returns the error if every tool failed."""
        commands = {
            "grim": ["grim", str(dest)],
            "gnome-screenshot": ["gnome-screenshot", "-f", str(dest)],
            "spectacle": ["spectacle", "-b", "-n", "-f", "-o", str(dest)],
            "scrot": ["scrot", str(dest)],
            "import": ["import", "-silent", "-window", "root", str(dest)],
        }
        tools = self._screenshot_tools()
        if not tools:
            return "no screenshot tool is installed (sudo apt install gnome-screenshot)"
        for tool in tools:
            if quiet(commands[tool], timeout=15) == 0 and dest.exists() and dest.stat().st_size:
                return None
        return f"{', '.join(tools)} couldn't capture the screen"

    def take_screenshot(self, filename: str | None = None) -> str:
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename.strip()) if filename else f"VEGA-Screenshot-{stamp}.png"
        if not safe.endswith(".png"):
            safe += ".png"
        folder = next((d for d in (Path.home() / "Desktop", Path.home() / "Pictures") if d.is_dir()), Path.home())
        dest = folder / safe
        error = self._capture_to(dest)
        return f"Saved screenshot to {dest}." if error is None else f"Screenshot failed: {error}."

    def capture_screen(self, max_edge: int) -> bytes:
        if not has_display():
            raise ScreenUnavailable("there's no display attached to look at")
        try:
            from PIL import Image
        except ImportError as e:
            raise ScreenUnavailable("screen vision needs Pillow (pip install pillow)") from e
        with tempfile.TemporaryDirectory(prefix="vega-screen-") as d:
            shot = Path(d) / "screen.png"
            error = self._capture_to(shot)
            if error:
                raise ScreenUnavailable(f"the screenshot failed: {error}")
            with Image.open(shot) as img:
                img = img.convert("RGB")
                img.thumbnail((max_edge, max_edge))
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=85)
                return buf.getvalue()

    def lock_screen(self) -> str:
        attempts: list[list[str]] = []
        if which("loginctl"):
            session = os.environ.get("XDG_SESSION_ID") or base.run(
                ["loginctl", "show-user", os.environ.get("USER", ""), "-p", "Display", "--value"],
                timeout=4).stdout.strip()
            attempts.append(["loginctl", "lock-session", session] if session else ["loginctl", "lock-session"])
        if which("dbus-send"):
            attempts.append(["dbus-send", "--session", "--type=method_call", "--dest=org.gnome.ScreenSaver",
                             "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver.Lock"])
        if which("xdg-screensaver"):
            attempts.append(["xdg-screensaver", "lock"])
        for cmd in attempts:
            if quiet(cmd, timeout=6) == 0:
                return "Screen locked."
        return "Could not lock the screen: no screen locker answered."

    # ---- voice & stats -------------------------------------------------------------
    def speak_command(self, voice: str, text: str) -> list[str] | None:
        # macOS voice names (Daniel, Samantha…) mean nothing to espeak: use British English.
        v = voice if voice and voice[0].islower() else "en-gb"
        if which("espeak-ng"):
            return ["espeak-ng", "-v", v, "-s", "170", text]
        if which("espeak"):
            return ["espeak", "-v", v, "-s", "170", text]
        if which("spd-say"):
            return ["spd-say", "-w", "-l", "en", text]
        return None

    @property
    def voice_label(self) -> str:
        return which("espeak-ng", "espeak", "spd-say") or "no system voice"

    def stats(self) -> dict:
        out: dict = {}
        batt = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        out["battery"] = {"percent": batt.percent, "plugged": batt.power_plugged} if batt else None
        if temps := temperatures():
            out["temps"] = temps
        return out


def temperatures() -> dict[str, float]:
    """CPU (and GPU, where the kernel reports one) temperature in °C."""
    try:
        sensors = psutil.sensors_temperatures()
    except (AttributeError, OSError):
        return {}
    out: dict[str, float] = {}
    for name, readings in sensors.items():
        if not readings:
            continue
        key = name.lower()
        current = max(r.current for r in readings)
        if "gpu" in key:
            out.setdefault("gpu", round(current, 1))
        elif any(k in key for k in ("cpu", "coretemp", "k10temp", "zenpower", "soc_thermal", "x86_pkg")):
            out.setdefault("cpu", round(current, 1))
    return out
