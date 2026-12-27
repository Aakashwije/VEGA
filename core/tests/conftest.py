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
