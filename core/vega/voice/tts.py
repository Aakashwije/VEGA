"""Text-to-speech: Kokoro (local neural voice) with macOS `say` as fallback.

Sentences are queued and spoken in order; stop() cuts off speech at once,
which is what makes barge-in work.
"""

import queue
import re
import subprocess
import threading
import time
from pathlib import Path

import sounddevice as sd

KOKORO_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")


def speakable(text: str) -> str:
    """Strip markdown and other things that sound bad read aloud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"[*_#>|~]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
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
            from kokoro_onnx import Kokoro

            self.kokoro = Kokoro(str(kdir / KOKORO_FILES[0]), str(kdir / KOKORO_FILES[1]))
        self.engine = "kokoro" if self.kokoro else "say"

        # Two stages so the next sentence is synthesized while this one plays.
        self._q: queue.Queue[tuple[int, str]] = queue.Queue()
        self._audio: queue.Queue[tuple[int, object, int]] = queue.Queue(maxsize=2)
        self._gen = 0
        self._busy: dict[int, int] = {}  # generation -> stages working on it
        self._last_active = 0.0
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        target = self._synth_worker if self.kokoro else self._say_worker
        threading.Thread(target=target, daemon=True, name="vega-tts").start()
        if self.kokoro:
            threading.Thread(target=self._play_worker, daemon=True, name="vega-tts-play").start()

    @property
    def label(self) -> str:
        return f"Kokoro · {self.voice}" if self.kokoro else f"macOS · {self.say_voice}"

    @property
    def speaking(self) -> bool:
        # The grace period covers hand-offs between the two stages.
        # Work left over from before a stop() doesn't count.
        return (self._busy.get(self._gen, 0) > 0 or not self._q.empty() or not self._audio.empty()
                or time.monotonic() - self._last_active < 0.35)

    def say(self, text: str) -> None:
        text = speakable(text)
        if text:
            self._q.put((self._gen, text))

    def stop(self) -> None:
        self._gen += 1
        self._last_active = 0.0
        for q in (self._q, self._audio):
            while not q.empty():
                try:
                    q.get_nowait()
                except queue.Empty:
                    break
        sd.stop()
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
                    self._audio.put((gen, samples, sr))
            except Exception:
                pass  # a bad sentence shouldn't kill the voice
            finally:
                self._working(gen, -1)

    def _play_worker(self) -> None:
        while True:
            gen, samples, sr = self._audio.get()
            if gen != self._gen:
                continue
            self._working(gen, 1)
            try:
                sd.play(samples, sr)
                end = time.monotonic() + len(samples) / sr
                while time.monotonic() < end:
                    if gen != self._gen:
                        sd.stop()
                        break
                    time.sleep(0.03)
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
