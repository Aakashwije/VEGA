"""The host layer: what's shared, the macOS and Linux backends (commands faked), Jetson detection,
and the toolbox offering only what the computer can do."""

import types
from pathlib import Path

import pytest
from vega import system
from vega.memory import Memory
from vega.router import needs_tools
from vega.system import base, jetson, linux, macos
from vega.tools import Toolbox

MAC_TOOLS = {"set_mute", "set_volume", "adjust_volume", "spotify_control", "spotify_play", "set_timer",
             "list_timers", "add_reminder", "quit_app", "set_dark_mode", "get_clipboard", "set_clipboard",
             "take_screenshot", "lock_screen", "calendar", "open_app", "open_url"}


# ---- shared -------------------------------------------------------------------------
def test_parse_spotify_uri_variants():
    assert system.parse_spotify_uri("spotify:track:0VjIjW4GlUZAMYd2vXMi3b") == "spotify:track:0VjIjW4GlUZAMYd2vXMi3b"
    assert (system.parse_spotify_uri("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b?si=abc")
            == "spotify:track:0VjIjW4GlUZAMYd2vXMi3b")
    assert (system.parse_spotify_uri("https://open.spotify.com/intl-de/playlist/37i9dQZF1DXcBWIGoYBM5M")
            == "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M")
    assert system.parse_spotify_uri("Blinding Lights") is None


def test_applescript_escaping():
    assert macos.escape_applescript('say "hi"\nnow\\done') == 'say \\"hi\\" now\\\\done'


def test_timer_manager_add_list_cancel():
    tm = system.TimerManager()
    created = tm.add(120, "Coffee break")
    active = tm.list_active()
    assert len(active) == 1 and active[0]["label"] == "Coffee break"
    assert active[0]["remaining_seconds"] > 100
    assert tm.cancel(created["id"]) is True
    assert tm.list_active() == []


def test_finished_timer_notifies_through_the_host(fake_host):
    system._timer_done("Tea", None)
    system._timer_done("Reminder", "Call mum")
    assert fake_host.calls == [("notify", "VEGA Timer Done", "Tea has finished."),
                               ("notify", "VEGA Reminder", "Call mum")]


def test_detect_honours_override(monkeypatch):
    assert isinstance(system.detect("mac"), macos.MacHost)
    assert isinstance(system.detect("linux"), linux.LinuxHost)
    monkeypatch.setattr(jetson, "read_model", lambda path=None: "")
    assert isinstance(system.detect("jetson"), jetson.JetsonHost)


def test_router_triggers_tools_for_device_tasks():
    for p in ["Mute my Mac", "Unmute audio", "Play Blinding Lights on Spotify", "Pause music",
              "Skip to next song", "Set a 5 minute timer", "Switch to dark mode", "Take a screenshot",
              "Lock my screen", "Quit Slack", "What is on my clipboard?", "How hot is the Jetson?",
              "lock the computer"]:
        assert needs_tools(p) is True, f"Expected needs_tools=True for: {p}"


# ---- the toolbox offers what the host can do --------------------------------------------
def test_toolbox_registers_every_tool_on_a_mac(tmp_path):
    tb = Toolbox(Memory(tmp_path / "tools.db"), confirm=lambda *_: False, cloud_available=False)
    assert MAC_TOOLS.issubset(tb.tools)
    assert "this Mac" in tb.tools["set_volume"].description


def test_toolbox_leaves_out_what_the_computer_cant_do(tmp_path, fake_host):
    fake_host.capabilities = {base.AUDIO}
    fake_host.device = "Jetson"
    tb = Toolbox(Memory(tmp_path / "tools.db"), confirm=lambda *_: False, cloud_available=False,
                 see=lambda q, img: "")
    for gone in ("open_app", "spotify_play", "quit_app", "set_dark_mode", "get_clipboard", "take_screenshot",
                 "look_at_screen", "lock_screen", "calendar"):
        assert gone not in tb.tools, gone
    for kept in ("set_volume", "set_timer", "add_reminder", "run_shell", "system_status", "daily_briefing"):
        assert kept in tb.tools, kept
    assert "this Jetson" in tb.tools["set_volume"].description
    assert "calendar" not in tb.tools["daily_briefing"].description


def test_reminders_without_a_reminders_app_become_todos_and_timers(tmp_path, fake_host):
    fake_host.capabilities = {base.NOTIFY}
    mem = Memory(tmp_path / "tools.db")
    tb = Toolbox(mem, confirm=lambda *_: False, cloud_available=False)
    assert "to-dos" in tb.call("add_reminder", {"title": "Water the plants"})
    out = tb.call("add_reminder", {"title": "Call mum", "due_minutes": 10})
    assert "in 10 min" in out
    assert [n["text"] for n in mem.notes()] == ["Water the plants", "Call mum"]
    [timer] = [t for t in system.timers.list_active() if t["label"] == "Reminder"]
    assert 590 <= timer["remaining_seconds"] <= 600
    system.timers.cancel(timer["id"])


def test_system_status_includes_jetson_readings(tmp_path, fake_host):
    fake_host.stats = lambda: {"battery": None, "gpu": 37.0, "temps": {"cpu": 51.2, "gpu": 49.0},
                               "power_mode": "MAXN_SUPER"}
    tb = Toolbox(Memory(tmp_path / "tools.db"), confirm=lambda *_: False, cloud_available=False)
    out = tb.call("system_status", {})
    assert "GPU 37%" in out and "CPU 51°C" in out and "Power mode MAXN_SUPER" in out


def test_run_shell_uses_the_hosts_shell(tmp_path, fake_host):
    tb = Toolbox(Memory(tmp_path / "tools.db"), confirm=lambda *_: True, cloud_available=False)
    assert "sh shell" in tb.tools["run_shell"].description
    assert tb.call("run_shell", {"command": "echo hi"}) == "exit 0\nhi"


# ---- Linux backend (commands faked) -----------------------------------------------------
class FakeCommands:
    """Stands in for subprocess and shutil.which: `installed` tools exist, `replies` set stdout."""

    def __init__(self, monkeypatch, installed, replies=None, codes=None):
        self.installed = set(installed)
        self.replies = replies or {}
        self.codes = codes or {}
        self.ran: list[list[str]] = []
        self.spawned: list[list[str]] = []
        monkeypatch.setattr(base.shutil, "which", lambda name: f"/usr/bin/{name}" if name in self.installed else None)
        monkeypatch.setattr(base.subprocess, "run", self.run)
        monkeypatch.setattr(linux.subprocess, "run", self.run)
        monkeypatch.setattr(linux, "spawn", self.spawned.append)

    def run(self, cmd, **kw):
        self.ran.append(list(cmd))
        key = " ".join(cmd)
        out = next((v for k, v in self.replies.items() if key.startswith(k)), "")
        code = next((v for k, v in self.codes.items() if key.startswith(k)), 0)
        return types.SimpleNamespace(stdout=out, stderr="", returncode=code)


@pytest.fixture
def linux_host(monkeypatch):
    monkeypatch.setattr(linux, "application_dirs", lambda: [])
    return linux.LinuxHost()


def test_linux_volume_with_pipewire(monkeypatch, linux_host):
    cmds = FakeCommands(monkeypatch, {"wpctl", "pactl"},
                        {"wpctl get-volume": "Volume: 0.40 [MUTED]\n"})
    assert linux_host.get_audio_status() == {"volume": 40, "muted": True}
    assert linux_host.set_volume(65) == "Volume set to 65%."
    assert ["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "65%"] in cmds.ran
    assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "0"] in cmds.ran, "a volume above 0 unmutes"
    assert linux_host.adjust_volume(-50) == "Volume set to 0%."
    assert ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1"] in cmds.ran


def test_linux_volume_falls_back_to_pulseaudio_then_alsa(monkeypatch, linux_host):
    FakeCommands(monkeypatch, {"pactl"}, {
        "pactl get-sink-volume": "Volume: front-left: 26214 /  40% / -23.88 dB,   front-right: 26214 /  40%",
        "pactl get-sink-mute": "Mute: no"})
    assert linux_host.get_audio_status() == {"volume": 40, "muted": False}
    cmds = FakeCommands(monkeypatch, {"amixer"}, {"amixer -M get Master": "Mono: Playback 30 [55%] [-9dB] [off]"})
    assert linux_host.get_audio_status() == {"volume": 55, "muted": True}
    linux_host.set_mute(False)
    assert ["amixer", "-q", "set", "Master", "unmute"] in cmds.ran
    FakeCommands(monkeypatch, set())
    assert "no volume control" in linux_host.set_volume(10)


def test_linux_media_prefers_spotify_then_any_player(monkeypatch, linux_host):
    cmds = FakeCommands(monkeypatch, {"playerctl"}, {
        "playerctl -l": "firefox.instance_1_2\nspotify\n",
        "playerctl -p spotify metadata": "Playing|||Blinding Lights|||The Weeknd|||After Hours|||spotify"})
    assert linux_host.now_playing()["track"] == "Blinding Lights"
    assert linux_host.media_control("skip").startswith("Done. Playing: “Blinding Lights”")
    assert ["playerctl", "-p", "spotify", "next"] in cmds.ran

    cmds = FakeCommands(monkeypatch, {"playerctl"}, {
        "playerctl -l": "firefox.instance_1_2\n",
        "playerctl metadata": "Paused|||A Video|||Someone||||||firefox"})
    assert linux_host.media_control("toggle").startswith("Done. Paused")
    assert ["playerctl", "play-pause"] in cmds.ran, "no -p: playerctl picks the active player"


def test_linux_media_with_nothing_open(monkeypatch, linux_host):
    FakeCommands(monkeypatch, {"playerctl"}, codes={"playerctl -l": 1})
    assert "Nothing is playing" in linux_host.media_control("pause")
    assert linux_host.media_control("status").endswith("is not running.")


def test_linux_play_without_the_spotify_app_uses_the_web_player(monkeypatch, linux_host):
    cmds = FakeCommands(monkeypatch, {"playerctl", "xdg-open"}, codes={"playerctl -l": 1})
    assert "web player" in linux_host.media_play("Blinding Lights")
    assert cmds.spawned[-1] == ["xdg-open", "https://open.spotify.com/search/Blinding%20Lights"]
    linux_host.media_play("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b")
    assert cmds.spawned[-1] == ["xdg-open", "https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b"]


def _desktop(dirpath: Path, name: str, body: str) -> None:
    dirpath.mkdir(parents=True, exist_ok=True)
    (dirpath / f"{name}.desktop").write_text("[Desktop Entry]\nType=Application\n" + body)


def test_linux_finds_apps_by_name_id_or_kind(tmp_path):
    apps = tmp_path / "applications"
    _desktop(apps, "firefox_firefox", "Name=Firefox Web Browser\nGenericName=Web Browser\nExec=firefox %u\n")
    _desktop(apps, "code", "Name=Visual Studio Code\nName[de]=Code\nExec=/usr/share/code/code --unity-launch %F\n"
                           "Keywords=vscode;editor;\n")
    _desktop(apps, "org.gnome.Terminal", "Name=Terminal\nExec=gnome-terminal\n")
    _desktop(apps, "hidden", "Name=Secret\nNoDisplay=true\nExec=secret\n")
    _desktop(apps, "org.gnome.Nautilus", "Name=Files\nExec=nautilus --new-window %U\n[Desktop Action new]\nName=New\n")
    entries = linux.desktop_entries([apps])
    find = lambda n: (linux.find_app(n, entries) or {}).get("_id")  # noqa: E731
    assert find("firefox") == "firefox_firefox"
    assert find("visual studio code") == "code"
    assert find("vscode") == "code"
    assert find("terminal") == "org.gnome.Terminal"
    assert find("web browser") == "firefox_firefox"
    assert find("files") == "org.gnome.Nautilus"
    assert find("secret") is None
    files = linux.find_app("files", entries)
    assert files["Name"] == "Files", "the Desktop Action's Name doesn't override the app's"
    assert linux.exec_argv(files) == ["nautilus", "--new-window"]
    assert linux.process_names(linux.find_app("vscode", entries), "vscode") == {"vscode", "code"}


def test_linux_open_app_launches_the_desktop_entry(monkeypatch, tmp_path, linux_host):
    apps = tmp_path / "applications"
    _desktop(apps, "org.gnome.Terminal", "Name=Terminal\nExec=gnome-terminal\n")
    monkeypatch.setattr(linux, "application_dirs", lambda: [apps])
    cmds = FakeCommands(monkeypatch, {"gtk-launch"})
    assert linux_host.open_app("Terminal") == "Opened Terminal."
    assert cmds.ran[-1] == ["gtk-launch", "org.gnome.Terminal"]
    cmds = FakeCommands(monkeypatch, set())
    assert linux_host.open_app("Terminal") == "Opened Terminal."
    assert cmds.spawned[-1] == ["gnome-terminal"], "without gtk-launch or gio it runs the Exec line"
    assert "Could not find" in linux_host.open_app("Photoshop")


def test_linux_quit_app_never_touches_protected_processes():
    assert linux.process_names(None, "python3") == set()
    assert linux.process_names(None, "gnome-shell") == set()
    assert linux.process_names(None, "Slack") == {"slack"}


def test_linux_clipboard_and_screenshot_pick_tools_for_the_session(monkeypatch, linux_host):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    FakeCommands(monkeypatch, {"wl-copy", "wl-paste", "xclip", "grim", "gnome-screenshot"})
    assert linux_host._clipboard_tools()[1] == ["wl-copy"]
    assert linux_host._screenshot_tools() == ["grim", "gnome-screenshot"]
    monkeypatch.delenv("WAYLAND_DISPLAY")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    FakeCommands(monkeypatch, {"xclip", "scrot", "gnome-screenshot"})
    assert linux_host._clipboard_tools() == (["xclip", "-selection", "clipboard", "-o"],
                                             ["xclip", "-selection", "clipboard"])
    assert linux_host._screenshot_tools() == ["scrot", "gnome-screenshot"]


def test_linux_capabilities_follow_the_display(monkeypatch):
    monkeypatch.setattr(linux, "application_dirs", lambda: [])
    FakeCommands(monkeypatch, {"wpctl", "playerctl", "notify-send", "xdg-open", "gsettings", "xclip", "scrot",
                               "loginctl"})
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert linux.LinuxHost().capabilities == {base.AUDIO, base.MEDIA, base.NOTIFY}
    monkeypatch.setenv("DISPLAY", ":0")
    caps = linux.LinuxHost().capabilities
    assert {base.APPS, base.DARK_MODE, base.CLIPBOARD, base.SCREENSHOT, base.LOCK} <= caps
    assert base.CALENDAR not in caps and base.REMINDERS not in caps


def test_linux_capture_screen_scales_to_jpeg(monkeypatch, linux_host):
    from PIL import Image

    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    cmds = FakeCommands(monkeypatch, {"scrot"})

    def scrot(cmd, **kw):
        cmds.ran.append(cmd)
        Image.new("RGB", (2560, 1440), "white").save(cmd[-1])
        return types.SimpleNamespace(returncode=0)
    monkeypatch.setattr(linux.subprocess, "run", scrot)
    jpeg = linux_host.capture_screen(1280)
    assert jpeg[:2] == b"\xff\xd8"
    import io
    assert Image.open(io.BytesIO(jpeg)).size == (1280, 720)
    assert not Path(cmds.ran[-1][-1]).exists(), "the screenshot isn't left on disk"


def test_linux_capture_screen_without_a_display(monkeypatch, linux_host):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    with pytest.raises(system.ScreenUnavailable, match="no display"):
        linux_host.capture_screen(1280)


def test_linux_lock_tries_each_locker(monkeypatch, linux_host):
    monkeypatch.setenv("XDG_SESSION_ID", "c2")
    cmds = FakeCommands(monkeypatch, {"loginctl", "xdg-screensaver"}, codes={"loginctl lock-session": 1})
    assert linux_host.lock_screen() == "Screen locked."
    assert cmds.ran[-2:] == [["loginctl", "lock-session", "c2"], ["xdg-screensaver", "lock"]]


def test_linux_voice_and_shell(monkeypatch, linux_host):
    FakeCommands(monkeypatch, {"espeak-ng"})
    assert linux_host.speak_command("Daniel", "Hello") == ["espeak-ng", "-v", "en-gb", "-s", "170", "Hello"]
    assert linux_host.speak_command("en-us", "Hi")[2] == "en-us"
    FakeCommands(monkeypatch, set())
    assert linux_host.speak_command("en-gb", "Hello") is None


def test_linux_temperatures(monkeypatch):
    t = lambda c: types.SimpleNamespace(current=c)  # noqa: E731
    monkeypatch.setattr(linux.psutil, "sensors_temperatures", lambda: {
        "cpu-thermal": [t(48.25)], "gpu-thermal": [t(46.0)], "tj-thermal": [t(50.1)], "acpitz": []}, raising=False)
    assert linux.temperatures() == {"cpu": 48.2, "gpu": 46.0}


# ---- Jetson --------------------------------------------------------------------------------
def test_jetson_detection_and_names(tmp_path):
    model = tmp_path / "model"
    model.write_bytes(b"NVIDIA Jetson Orin Nano Engineering Reference Developer Kit Super\x00")
    release = tmp_path / "nv_tegra_release"
    assert jetson.is_jetson(release, model)
    assert not jetson.is_jetson(release, tmp_path / "missing")
    assert jetson.short_model(jetson.read_model(model)) == "Jetson Orin Nano Super"
    assert jetson.short_model("NVIDIA Jetson AGX Orin Developer Kit") == "Jetson AGX Orin"
    release.write_text("# R36 (release), REVISION: 4.3, GCID: 38968081, BOARD: generic, EABI: aarch64\n")
    assert jetson.jetpack_release(release) == "L4T R36.4.3"


def test_jetson_gpu_load_and_power_mode(monkeypatch, tmp_path):
    load = tmp_path / "load"
    load.write_text("372\n")
    assert jetson.gpu_load((str(tmp_path / "nope"), str(load))) == 37.2
    monkeypatch.setattr(linux, "application_dirs", lambda: [])
    monkeypatch.setattr(jetson, "read_model", lambda path=None: "NVIDIA Jetson Orin Nano Developer Kit")
    host = jetson.JetsonHost()
    FakeCommands(monkeypatch, {"nvpmodel"}, {"nvpmodel -q": "NV Power Mode: MAXN_SUPER\n2\n"})
    assert host.power_mode() == "MAXN_SUPER"
    assert host.info()["model"] == "Jetson Orin Nano"
    assert host.device == "Jetson"


def test_jetson_power_mode_is_read_right_after_boot(monkeypatch):
    # time.monotonic() counts from boot, so it is tiny when VEGA starts with the computer.
    monkeypatch.setattr(linux, "application_dirs", lambda: [])
    monkeypatch.setattr(jetson, "read_model", lambda path=None: "NVIDIA Jetson Orin Nano Developer Kit")
    monkeypatch.setattr(jetson.time, "monotonic", lambda: 5.0)
    host = jetson.JetsonHost()
    FakeCommands(monkeypatch, {"nvpmodel"}, {"nvpmodel -q": "NV Power Mode: 15W\n0\n"})
    assert host.power_mode() == "15W"


# ---- macOS backend (commands faked) ----------------------------------------------------------
def test_mac_capture_screen_scales_and_cleans_up(monkeypatch):
    calls = []
    jpeg = b"\xff\xd8\xff\xe0fake-jpeg"

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "osascript":
            return types.SimpleNamespace(stdout="granted\n", stderr="", returncode=0)
        if cmd[0] == "screencapture":
            Path(cmd[-1]).write_bytes(jpeg)
        return types.SimpleNamespace(stdout="", stderr="", returncode=0)

    monkeypatch.setattr(macos.subprocess, "run", run)
    assert macos.MacHost().capture_screen(1280) == jpeg
    osa, shot, sips = calls
    assert osa[-1] == "1", "asks for Screen Recording access if needed"
    assert shot[:5] == ["screencapture", "-x", "-m", "-t", "jpg"]
    assert sips[:3] == ["sips", "-Z", "1280"]
    assert not Path(shot[-1]).exists()


def test_mac_capture_screen_without_permission(monkeypatch):
    calls = []
    monkeypatch.setattr(macos.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or types.SimpleNamespace(
        stdout="denied\n", stderr="", returncode=0))
    with pytest.raises(system.ScreenUnavailable, match="Screen & System Audio Recording"):
        macos.MacHost().capture_screen(1280)
    assert [c[0] for c in calls] == ["osascript"], "never captures without permission"


def test_mac_volume_reads_applescript(monkeypatch):
    monkeypatch.setattr(macos.subprocess, "run", lambda cmd, **kw: types.SimpleNamespace(
        stdout="output volume:42, input volume:50, alert volume:100, output muted:false", stderr="", returncode=0))
    assert macos.MacHost().get_audio_status() == {"volume": 42, "muted": False}
