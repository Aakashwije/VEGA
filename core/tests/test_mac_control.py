"""Tests for macOS control helpers (URI parsing, escaping, timers, routing, tool schemas)."""

from vega import mac_control
from vega.memory import Memory
from vega.router import needs_tools
from vega.tools import Toolbox


def test_parse_spotify_uri_variants():
    assert mac_control.parse_spotify_uri("spotify:track:0VjIjW4GlUZAMYd2vXMi3b") == "spotify:track:0VjIjW4GlUZAMYd2vXMi3b"
    assert (
        mac_control.parse_spotify_uri("https://open.spotify.com/track/0VjIjW4GlUZAMYd2vXMi3b?si=abc")
        == "spotify:track:0VjIjW4GlUZAMYd2vXMi3b"
    )
    assert (
        mac_control.parse_spotify_uri("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")
        == "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M"
    )
    assert mac_control.parse_spotify_uri("Blinding Lights") is None


def test_applescript_escaping():
    assert mac_control._escape_applescript('say "hi"\nnow\\done') == 'say \\"hi\\" now\\\\done'


def test_timer_manager_add_list_cancel():
    tm = mac_control.TimerManager()
    created = tm.add(120, "Coffee break")
    active = tm.list_active()
    assert len(active) == 1
    assert active[0]["label"] == "Coffee break"
    assert active[0]["remaining_seconds"] > 100
    assert tm.cancel(created["id"]) is True
    assert tm.list_active() == []


def test_router_triggers_tools_for_mac_and_spotify_tasks():
    prompts = [
        "Mute my Mac",
        "Unmute audio",
        "Play Blinding Lights on Spotify",
        "Pause music",
        "Skip to next song",
        "Set a 5 minute timer",
        "Switch to dark mode",
        "Take a screenshot",
        "Lock my screen",
        "Quit Slack",
        "What is on my clipboard?",
    ]
    for p in prompts:
        assert needs_tools(p) is True, f"Expected needs_tools=True for: {p}"


def test_toolbox_registers_all_mac_control_tools(tmp_path):
    mem = Memory(tmp_path / "tools.db")
    tb = Toolbox(mem, confirm=lambda *_: False, cloud_available=False)
    expected = {
        "set_mute",
        "set_volume",
        "adjust_volume",
        "spotify_control",
        "spotify_play",
        "set_timer",
        "list_timers",
        "add_reminder",
        "quit_app",
        "set_dark_mode",
        "get_clipboard",
        "set_clipboard",
        "take_screenshot",
        "lock_screen",
    }
    assert expected.issubset(set(tb.tools.keys()))
