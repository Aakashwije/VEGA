"""Unit tests for VEGA request routing heuristics and explicit overrides."""

from vega.router import needs_tools, route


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
