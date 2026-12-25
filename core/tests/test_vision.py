"""Unit tests for screen vision (screencapture, osascript and models faked)."""

import base64
import types
from pathlib import Path

import pytest
from vega import vision
from vega.config import load_config
from vega.llm_cloud import AnthropicLLM, OpenAICompatLLM
from vega.router import needs_tools
from vega.tools import Toolbox

JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


def fake_subprocess(monkeypatch, access="granted", capture_ok=True):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0] == "osascript":
            return types.SimpleNamespace(stdout=access + "\n", stderr="", returncode=0)
        if cmd[0] == "screencapture":
            if capture_ok:
                Path(cmd[-1]).write_bytes(JPEG)
                return types.SimpleNamespace(stdout="", stderr="", returncode=0)
            return types.SimpleNamespace(stdout="", stderr="could not create image", returncode=1)
        return types.SimpleNamespace(stdout="", stderr="", returncode=0)  # sips

    monkeypatch.setattr(vision.subprocess, "run", run)
    return calls


def test_capture_screen_scales_and_cleans_up(monkeypatch):
    calls = fake_subprocess(monkeypatch)
    assert vision.capture_screen() == JPEG
    osa, shot, sips = calls
    assert osa[-1] == "1", "asks for Screen Recording access if needed"
    assert shot[:5] == ["screencapture", "-x", "-m", "-t", "jpg"]
    assert sips[:3] == ["sips", "-Z", "1280"]
    assert not Path(shot[-1]).exists(), "the screenshot isn't left on disk"


def test_capture_screen_without_permission(monkeypatch):
    calls = fake_subprocess(monkeypatch, access="denied")
    with pytest.raises(vision.ScreenUnavailable, match="Screen & System Audio Recording"):
        vision.capture_screen()
    assert [c[0] for c in calls] == ["osascript"], "never captures without permission"


def test_capture_screen_failure(monkeypatch):
    fake_subprocess(monkeypatch, capture_ok=False)
    with pytest.raises(vision.ScreenUnavailable, match="could not create image"):
        vision.capture_screen()


def test_ask_local_sends_image_with_room_in_context():
    seen = {}

    class Client:
        def chat(self, **kw):
            seen.update(kw)
            return types.SimpleNamespace(message=types.SimpleNamespace(content=" An Xcode build error. "))

    assert vision.ask_local(Client(), "qwen3.5:4b", "What's the error?", JPEG) == "An Xcode build error."
    [msg] = seen["messages"]
    assert msg["images"] == [JPEG] and "What's the error?" in msg["content"]
    assert seen["options"]["num_ctx"] >= 8192 and seen["think"] is False


def test_cloud_providers_send_base64_jpeg():
    b64 = base64.b64encode(JPEG).decode()

    anthropic = AnthropicLLM.__new__(AnthropicLLM)
    anthropic.model = "claude-sonnet-5-5"
    sent = {}

    def create(**kw):
        sent.update(kw)
        return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text="A terminal.")])

    anthropic.client = types.SimpleNamespace(messages=types.SimpleNamespace(create=create))
    assert vision.ask_cloud(anthropic, "What's open?", JPEG) == "A terminal."
    image, text = sent["messages"][0]["content"]
    assert image["source"] == {"type": "base64", "media_type": "image/jpeg", "data": b64}
    assert "What's open?" in text["text"]

    openai = OpenAICompatLLM.__new__(OpenAICompatLLM)
    openai.model = "gpt-x"

    def complete(**kw):
        sent.update(kw)
        msg = types.SimpleNamespace(content="Safari.")
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])

    openai.client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=complete)))
    assert vision.ask_cloud(openai, "What's open?", JPEG) == "Safari."
    assert sent["messages"][0]["content"][0]["image_url"]["url"] == f"data:image/jpeg;base64,{b64}"


def test_look_at_screen_tool(monkeypatch, tmp_memory):
    assert "look_at_screen" not in Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False).tools

    asked = []
    tb = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False,
                 see=lambda q, img: asked.append((q, img)) or "a build error")
    monkeypatch.setattr(vision, "capture_screen", lambda: JPEG)
    assert tb.call("look_at_screen", {"question": "what's wrong?"}) == "What the screen shows: a build error"
    assert asked == [("what's wrong?", JPEG)]

    def denied():
        raise vision.ScreenUnavailable("Screen Recording isn't allowed")
    monkeypatch.setattr(vision, "capture_screen", denied)
    assert tb.call("look_at_screen", {"question": "x"}) == "I can't see the screen: Screen Recording isn't allowed."


@pytest.mark.parametrize("mode,cloud,expect", [
    ("local", None, "local"),
    ("cloud", object(), "cloud"),
    ("cloud", None, "local"),
    ("off", object(), None),
])
def test_brain_picks_vision_model(monkeypatch, tmp_path, mode, cloud, expect):
    from vega import brain as brain_mod

    monkeypatch.setenv("VEGA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VEGA_VISION", mode)
    monkeypatch.setattr(brain_mod, "make_cloud", lambda cfg: cloud)
    monkeypatch.setattr(vision, "ask_local", lambda *a: "local")
    monkeypatch.setattr(vision, "ask_cloud", lambda *a: "cloud")
    see = brain_mod.Brain(load_config(), confirm=lambda *_: False).tools.see
    assert (see("q", JPEG) if see else None) == expect


@pytest.mark.parametrize("text", ["what's on my screen", "can you see this window", "read this error for me"])
def test_router_offers_tools_for_screen_questions(text):
    assert needs_tools(text)
