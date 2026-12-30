"""The voice pipeline without a sound card: chunking, spoken text, and the audio helpers' recovery."""

import os
import signal
import sys
import time

import numpy as np
import pytest

from conftest import install_voice_stub

install_voice_stub()  # the package's VoiceLoop needs real audio; these submodules don't

from vega.voice.audio import Mic, MicUnavailable  # noqa: E402
from vega.voice.output import RATE, AudioOut, to_pcm  # noqa: E402
from vega.voice.tts import CLAUSE_PAUSE, SENTENCE_PAUSE, SentenceBuffer, pause_after, speakable  # noqa: E402


def stream(text: str, size: int = 3) -> list[str]:
    """Feed `text` the way the model streams it, a few characters at a time."""
    buf, out = SentenceBuffer(), []
    for i in range(0, len(text), size):
        out += buf.feed(text[i:i + size])
    return out + buf.flush()


def test_first_piece_starts_at_a_comma_then_whole_sentences():
    assert stream("In Colombo it's 26 degrees and clear, heading for 31 later. Take an umbrella, sir.") == [
        "In Colombo it's 26 degrees and clear,", "heading for 31 later.", "Take an umbrella, sir."]
    assert stream("Good evening, sir. How may I help?") == ["Good evening, sir.", "How may I help?"], \
        "a short opening clause isn't split off"


def test_abbreviations_and_lists_dont_end_a_sentence():
    assert stream("Mr. Smith meets Dr. Rao at 3:30 p.m. tomorrow. Shall I remind you?") == [
        "Mr. Smith meets Dr. Rao at 3:30 p.m. tomorrow.", "Shall I remind you?"]
    assert stream("Two things:\n1. Buy milk\n2. Call mum") == ["Two things:", "1. Buy milk", "2. Call mum"]


def test_code_is_never_read_out():
    assert stream("Here you go:\n```python\nprint('hi')\n```\nRun it.") == ["Here you go:", "Run it."]


def test_very_long_sentences_are_split():
    pieces = stream("word " * 120)
    assert len(pieces) > 1 and all(len(p) <= 230 for p in pieces)


def test_spoken_forms():
    assert speakable("It's **26°C** with an 84% chance of rain & wind ~20 km/h 🌧️") == \
        "It's 26 degrees with an 84 percent chance of rain and wind about 20 kilometres per hour"
    assert speakable("See [the docs](https://x.y) or https://a.b/c, e.g. now.") == \
        "See the docs or the link for example, now."
    assert pause_after("Done, sir.") == SENTENCE_PAUSE and pause_after("Well,") == CLAUSE_PAUSE


def test_to_pcm_clips_and_pads():
    pcm = to_pcm(np.array([2.0, -2.0, 0.5], dtype=np.float32), pause_s=0.001)
    samples = np.frombuffer(pcm, dtype="<i2")
    assert list(samples[:3]) == [32767, -32767, 16383] and len(samples) == 3 + int(0.001 * RATE)


@pytest.fixture
def out():
    o = AudioOut(env={"VEGA_PLAYER_NULL": "1"})  # consumes audio in real time, plays nothing
    o.start()
    assert o.ready.wait(10)
    yield o
    o.close()


def wait_idle(o: AudioOut, limit: float = 10.0) -> float:
    start = time.monotonic()
    while o.busy:
        assert time.monotonic() - start < limit, "playback never finished"
        time.sleep(0.01)
    return time.monotonic() - start


def test_playback_takes_real_time_and_finishes(out):
    out.play(np.zeros(RATE // 2, dtype=np.float32))
    out.play(np.zeros(RATE // 4, dtype=np.float32))
    assert 0.6 < wait_idle(out) < 2.0


def test_a_crashed_player_is_replaced_and_resumes_near_where_it_stopped(out):
    out.play(np.zeros(RATE * 2, dtype=np.float32))
    time.sleep(0.8)
    os.kill(out._proc.pid, signal.SIGKILL)  # what PortAudio does when a device vanishes
    wait_idle(out)
    assert out.restarts == 1
    [resumed] = out.resumed_from
    assert 0.1 * RATE < resumed < 0.8 * RATE, "picked up a little before the cut, not from the start"


def test_a_device_change_restarts_the_player_and_keeps_playing(out):
    out.play(np.zeros(RATE, dtype=np.float32))
    time.sleep(0.3)
    first = out._proc.pid
    out._send(b"X")  # the test player's stand-in for macOS switching the default device
    wait_idle(out)
    assert out._proc.pid != first and out.restarts == 1


def test_flush_stops_at_once(out):
    out.play(np.zeros(RATE * 3, dtype=np.float32))
    time.sleep(0.2)
    out.flush()
    assert not out.busy
    out.play(np.zeros(RATE // 5, dtype=np.float32))
    assert wait_idle(out) < 1.5, "and the next reply plays straight away"


FAKE_MIC = """
import sys, time, struct
out = sys.stdout.buffer
for _ in range({frames}):
    out.write(struct.pack("<480f", *([0.01] * 480))); out.flush(); time.sleep(0.01)
sys.exit({code})
"""


def test_mic_survives_its_helper_exiting():
    mic = Mic(cmd=[sys.executable, "-c", FAKE_MIC.format(frames=5, code=0)])  # 0: device changed
    mic.start(timeout=5)
    got = 0
    deadline = time.monotonic() + 5
    while got < 12 and time.monotonic() < deadline:
        got += mic.read(0.5) is not None
    mic.stop()
    assert got >= 12 and mic.restarts >= 2, "a new helper took over each time"


def test_mic_that_cant_open_reports_instead_of_hanging():
    mic = Mic(cmd=[sys.executable, "-c", "import sys; sys.stderr.write('no permission\\n'); sys.exit(2)"])
    with pytest.raises(MicUnavailable, match="no permission"):
        mic.start(timeout=5)
