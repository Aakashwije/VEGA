"""Shared pytest fixtures for VEGA Core tests (isolated temp DB & headless voice stub)."""

import sys
import types
from pathlib import Path

import pytest


class _StubVoiceLoop:
    """Headless voice loop stand-in so API tests run on CI without PortAudio."""

    def __init__(self, cfg, submit, on_state):
        self.cfg = cfg
        self.wake_enabled = False
        self.state = "ready"

    def start(self):
        pass

    def stop(self):
        pass

    def on_event(self, ev):
        pass

    def push_to_talk(self):
        self.state = "listening"

    def set_wake(self, enabled: bool):
        self.wake_enabled = bool(enabled)

    def stop_speaking(self):
        self.state = "ready"

    def status(self):
        return {
            "type": "voice",
            "state": self.state,
            "wake": self.wake_enabled,
            "wake_word": self.cfg.wake_word,
            "tts": "stub",
            "stt": "stub",
        }


def install_voice_stub() -> None:
    if "vega.voice" not in sys.modules:
        mod = types.ModuleType("vega.voice")
        mod.VoiceLoop = _StubVoiceLoop  # type: ignore[attr-defined]
        # Submodules (the chunker, the audio helpers) still import from the real package.
        mod.__path__ = [str(Path(__file__).resolve().parents[1] / "vega" / "voice")]  # type: ignore[attr-defined]
        sys.modules["vega.voice"] = mod


@pytest.fixture
def tmp_memory(tmp_path: Path):
    from vega.memory import Memory

    return Memory(tmp_path / "test.db")


class FakeHost:
    """A computer that can do everything and records what it was asked, so tests don't
    depend on (or touch) the machine they run on."""

    kind = "mac"
    os_name = "TestOS"
    device = "Mac"
    shell = "/bin/sh"
    player_name = "Spotify"
    voice_label = "test voice"

    def __init__(self):
        from vega.system import base

        self.calls: list[tuple] = []
        self.capabilities = {base.AUDIO, base.MEDIA, base.APPS, base.NOTIFY, base.REMINDERS, base.DARK_MODE,
                             base.CLIPBOARD, base.SCREENSHOT, base.SCREEN_VISION, base.LOCK, base.CALENDAR}
        self.volume = 50

    def has(self, cap):
        return cap in self.capabilities

    def info(self):
        return {"kind": self.kind, "os": self.os_name, "device": self.device,
                "capabilities": sorted(self.capabilities)}

    def stats(self):
        return {"battery": None}

    def get_audio_status(self):
        return {"volume": self.volume, "muted": False}

    def set_volume(self, level):
        self.calls.append(("set_volume", level))
        self.volume = level
        return f"Volume set to {level}%."

    def adjust_volume(self, delta):
        return self.set_volume(max(0, min(100, self.volume + int(delta))))

    def notify(self, title, message):
        self.calls.append(("notify", title, message))
        return "Notification sent."

    def now_playing(self):
        return {"running": False, "playing": False, "track": "", "artist": "", "album": ""}

    def __getattr__(self, name):  # any other action: record it and say it worked
        def action(*args, **kw):
            self.calls.append((name, *args))
            return f"{name} done."
        return action


@pytest.fixture(autouse=True)
def fake_host(monkeypatch):
    from vega import system

    host = FakeHost()
    monkeypatch.setattr(system, "host", host)
    return host
