"""Unit tests for VEGA request routing heuristics and explicit overrides."""

import pytest
from vega.router import likely_tools, needs_tools, route


def test_forced_local_override():
    r = route("/local design a distributed consensus algorithm", cloud_available=True)
    assert r.target == "local"
    assert r.reason == "forced local"
    assert r.text == "design a distributed consensus algorithm"


def test_forced_think_with_cloud():
    r = route("/think what time is it", cloud_available=True)
    assert r.target == "cloud"
    assert r.reason == "forced cloud"
    assert r.text == "what time is it"


def test_forced_think_without_cloud_falls_back_local():
    r = route("/think explain quantum entanglement", cloud_available=False)
    assert r.target == "local"
    assert r.reason == "no cloud configured"
    assert r.text == "explain quantum entanglement"


def test_code_block_routes_to_cloud_when_available():
    r = route("Fix this:\n```python\nprint(1/0)\n```", cloud_available=True)
    assert r.target == "cloud"
    assert r.reason == "long input or code"


def test_long_input_routes_to_cloud():
    r = route("hello " * 200, cloud_available=True)
    assert r.target == "cloud"


def test_deep_hint_requires_six_words():
    short = route("debug this", cloud_available=True)
    assert short.target == "local"

    detailed = route("Please debug this race condition in our async worker pool", cloud_available=True)
    assert detailed.target == "cloud"
    assert detailed.reason == "complex request"


def test_everyday_chat_stays_local():
    r = route("Good morning Vega, how are you?", cloud_available=True)
    assert r.target == "local"
    assert r.reason == "everyday request"


def test_needs_tools_detection():
    assert needs_tools("What is my battery level?") is True
    assert needs_tools("Add a note to call mom") is True
    assert needs_tools("Tell me a dry joke") is False


# Realistic requests and where they should go when a cloud brain is configured.
ROUTES = [
    # everyday → local
    ("what time is it", "local"),
    ("open spotify and play some lofi", "local"),
    ("remind me to call mum at 6", "local"),
    ("how much battery do I have left", "local"),
    ("tell me a joke", "local"),
    ("what's the weather like in Colombo", "local"),
    ("add milk to my to-do list", "local"),
    ("who won the match last night", "local"),
    ("thanks VEGA", "local"),
    ("summarise what's on my screen", "local"),
    # deep → cloud
    ("can you explain the trade-offs between postgres and sqlite for a desktop app", "cloud"),
    ("help me debug why my swift build fails with a concurrency error", "cloud"),
    ("write me a python script that renames all photos by date taken", "cloud"),
    ("design a database schema for a habit tracking app with streaks", "cloud"),
    ("explain how transformers work step by step", "cloud"),
    ("compare the iPhone 17 and Pixel 11 cameras in depth", "cloud"),
    ("draft a cover letter for a senior iOS engineer role at a fintech startup", "cloud"),
    ("plan a 5 day itinerary for Japan in spring with a budget breakdown", "cloud"),
    ("review my business plan for a coffee subscription and point out risks", "cloud"),
    ("translate this paragraph into formal German and explain the grammar choices", "cloud"),
]


@pytest.mark.parametrize("text,target", ROUTES)
def test_realistic_routing(text, target):
    assert route(text, cloud_available=True).target == target


@pytest.mark.parametrize("text,tool", [
    ("set a timer for 5 minutes", "set_timer"), ("remind me to call mum at 6", "add_reminder"),
    ("what's the weather like tomorrow", "weather"), ("pause the music", "spotify_control"),
    ("play some lofi", "spotify_play"), ("turn the volume up a bit", "adjust_volume"),
    ("what's on my screen", "look_at_screen"), ("what does my lease say about pets", "search_documents"),
    ("remember that I take my coffee black", "remember"), ("open safari", "open_app"),
])
def test_likely_tools_names_the_tool(text, tool):
    assert tool in likely_tools(text)[:2]


@pytest.mark.parametrize("text", ["hi vega", "tell me a joke", "thanks!", "what's 15 percent of 240?",
                                  "explain black holes in one sentence"])
def test_likely_tools_stays_quiet_for_chat(text):
    assert likely_tools(text) == []
