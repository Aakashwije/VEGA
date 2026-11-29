"""Text-to-speech: Kokoro (local neural voice) with macOS `say` as fallback.

Sentences are synthesized in order and handed to the shared audio player,
so the next one is ready while the current one plays. stop() cuts speech
off at once, which is what makes barge-in work.
"""

import queue
import re
import subprocess
import threading
import time
from pathlib import Path

from .audio import player

KOKORO_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")


def speakable(text: str) -> str:
    """Strip markdown and other things that sound bad read aloud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"[*_#>|~]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]", "", text)  # emoji
    return re.sub(r"\s+", " ", text).strip()


class SentenceBuffer:
    """Collects streamed tokens and releases whole sentences for speaking."""

    BOUNDARY = re.compile(r"(?<=[.!?…])\s+|\n+")

    def __init__(self):
        self.buf = ""

    def feed(self, text: str) -> list[str]:
        # Code is shown, not read: drop finished blocks, hold back an unfinished one.
        self.buf = re.sub(r"```.*?```", " ", self.buf + text, flags=re.DOTALL)
        head, fence, tail = self.buf.partition("```")
        parts = self.BOUNDARY.split(head)
        self.buf = parts.pop() + fence + tail
        return [p for p in parts if p.strip()]

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.partition("```")[0], ""
        return [rest] if rest.strip() else []


class TTS:
    def __init__(self, engine: str, voice: str, say_voice: str, models_dir: Path):
        self.say_voice = say_voice
        self.voice = voice
        self.kokoro = None
        kdir = models_dir / "kokoro"
        if engine == "kokoro" and all((kdir / f).exists() for f in KOKORO_FILES):
            import onnxruntime as ort
            from kokoro_onnx import Kokoro

            # Leave CPU for speech recognition and the audio thread.
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 4
            opts.inter_op_num_threads = 1
            session = ort.InferenceSession(str(kdir / KOKORO_FILES[0]), opts,
                                           providers=["CPUExecutionProvider"])
            self.kokoro = Kokoro.from_session(session, str(kdir / KOKORO_FILES[1]))
        self.engine = "kokoro" if self.kokoro else "say"

        self._q: queue.Queue[tuple[int, str]] = queue.Queue()
        self._gen = 0
        self._busy: dict[int, int] = {}  # generation -> stages working on it
        self._last_active = 0.0
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        target = self._synth_worker if self.kokoro else self._say_worker
        threading.Thread(target=target, daemon=True, name="vega-tts").start()

    @property
    def label(self) -> str:
        return f"Kokoro · {self.voice}" if self.kokoro else f"macOS · {self.say_voice}"

    @property
    def speaking(self) -> bool:
        # Work left over from before a stop() doesn't count; the grace period
        # covers the hand-off between synthesis and playback.
        return (self._busy.get(self._gen, 0) > 0 or not self._q.empty()
                or (self.kokoro is not None and player().busy)
                or time.monotonic() - self._last_active < 0.35)

    def say(self, text: str) -> None:
        text = speakable(text)
        if text:
            self._q.put((self._gen, text))

    def stop(self) -> None:
        self._gen += 1
        self._last_active = 0.0
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        if self.kokoro:
            player().clear()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def _working(self, gen: int, delta: int) -> None:
        with self._lock:
            self._busy[gen] = self._busy.get(gen, 0) + delta
            if self._busy[gen] <= 0:
                del self._busy[gen]
            if gen == self._gen:
                self._last_active = time.monotonic()

    def _synth_worker(self) -> None:
        while True:
            gen, text = self._q.get()
            if gen != self._gen:
                continue
            self._working(gen, 1)
            try:
                samples, sr = self.kokoro.create(text, voice=self.voice, speed=1.05, lang="en-gb")
                if gen == self._gen:
                    player().play(samples, sr)
            except Exception:
                pass  # a bad sentence shouldn't kill the voice
            finally:
                self._working(gen, -1)

    def _say_worker(self) -> None:
        while True:
            gen, text = self._q.get()
            if gen != self._gen:
                continue
            self._working(gen, 1)
            try:
                self._speak_say(gen, text)
            finally:
                self._working(gen, -1)

    def _speak_say(self, gen: int, text: str) -> None:
        self._proc = subprocess.Popen(["say", "-v", self.say_voice, "-r", "190", text])
        while self._proc.poll() is None:
            if gen != self._gen:
                self._proc.terminate()
                return
            time.sleep(0.03)
