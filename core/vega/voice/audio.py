"""Microphone capture (in a helper process) and an energy-based voice activity detector."""

import collections
import os
import queue
import subprocess
import sys
import threading
import time

import numpy as np

from .capture import FRAME_BYTES
from .output import CORE_DIR

FRAME_MS = 30
MAX_QUICK_FAILURES = 3


class MicUnavailable(Exception):
    pass


class Mic:
    """Continuous 16 kHz mono capture, delivered as 30 ms float32 frames.

    The audio comes from `python -m vega.voice.capture`; when that exits
    (headphones disconnected, default input changed) a new one takes over on
    the current device, with at most a fraction of a second missing.
    """

    def __init__(self, cmd: list[str] | None = None):
        self._cmd = cmd or [sys.executable, "-m", "vega.voice.capture"]
        self._frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=2000)
        self._proc: subprocess.Popen | None = None
        self._running = False
        self._live = threading.Event()  # audio is arriving
        self._failures = 0
        self.error = ""
        self.restarts = 0

    def start(self, timeout: float = 6.0) -> None:
        """Start capturing; returns once audio arrives. Raises MicUnavailable if it can't."""
        self._running = True
        self._spawn()
        if not self._live.wait(timeout) or self.failed:
            self.stop()
            raise MicUnavailable(self.error or "the microphone didn't start")

    def stop(self) -> None:
        self._running = False
        proc, self._proc = self._proc, None
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)

    def read(self, timeout: float = 0.5) -> np.ndarray | None:
        try:
            return self._frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain(self) -> None:
        while not self._frames.empty():
            self._frames.get_nowait()

    def _spawn(self) -> None:
        self._live.clear()
        self._proc = subprocess.Popen(
            self._cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
            env={**os.environ, "PYTHONPATH": CORE_DIR}, cwd=CORE_DIR,
        )
        threading.Thread(target=self._pump, args=(self._proc,), daemon=True, name="vega-mic").start()

    def _pump(self, proc: subprocess.Popen) -> None:
        started = time.monotonic()
        while True:
            data = proc.stdout.read(FRAME_BYTES)
            if len(data) < FRAME_BYTES:
                break
            self._live.set()
            try:
                self._frames.put_nowait(np.frombuffer(data, dtype=np.float32))
            except queue.Full:
                pass  # the consumer is behind; dropping audio beats stalling
        code = proc.wait()
        err = proc.stderr.read().decode(errors="replace").strip()
        if not self._running or proc is not self._proc:
            return
        if code != 0 and time.monotonic() - started < 3:
            self._failures += 1
        elif code != 0:
            self._failures = 1
        if err:
            self.error = err.splitlines()[-1]
        if self._failures >= MAX_QUICK_FAILURES:
            self._running = False
            self.error = self.error or "the microphone keeps failing"
            self._live.set()  # wake start() so it can report the error
            return
        if code != 0:
            time.sleep(0.2 * self._failures)
        if self._running:
            self.restarts += 1
            self._spawn()

    @property
    def failed(self) -> bool:
        return not self._running and bool(self.error)


def level_db(frame: np.ndarray) -> float:
    return 20 * np.log10(np.sqrt(np.mean(frame * frame)) + 1e-10)


class Segmenter:
    """Splits the frame stream into utterances.

    Speech starts when a few frames rise `margin_db` above an adaptive noise
    floor, and ends after `end_ms` of quiet. feed() returns ("start", None)
    at speech onset and ("end", audio) when an utterance is complete.
    """

    def __init__(self, end_ms=600, preroll_ms=300, max_s=15.0, min_ms=350, onset_frames=3):
        self.end_frames = end_ms // FRAME_MS
        self.max_frames = int(max_s * 1000 // FRAME_MS)
        self.min_frames = min_ms // FRAME_MS
        self.onset_frames = onset_frames
        self.preroll: collections.deque = collections.deque(maxlen=preroll_ms // FRAME_MS)
        self.floor = -60.0
        self.reset()

    def reset(self) -> None:
        self.active = False
        self.hot = 0
        self.quiet = 0
        self.buf: list[np.ndarray] = []
        self.preroll.clear()

    def feed(self, frame: np.ndarray, margin_db: float = 12.0):
        db = level_db(frame)
        loud = db > max(self.floor + margin_db, -55.0)

        if not self.active:
            self.preroll.append(frame)
            if loud:
                self.hot += 1
                if self.hot >= self.onset_frames:
                    self.active, self.quiet = True, 0
                    self.buf = list(self.preroll)
                    return "start", None
            else:
                self.hot = 0
                self.floor = max(-80.0, 0.97 * self.floor + 0.03 * db)
            return None, None

        self.buf.append(frame)
        self.quiet = 0 if loud else self.quiet + 1
        if self.quiet >= self.end_frames or len(self.buf) >= self.max_frames:
            frames = self.buf
            self.reset()
            if len(frames) - self.end_frames >= self.min_frames:
                return "end", np.concatenate(frames)
            return "end", None
        return None, None


def chime_samples(sr: int = 24000) -> np.ndarray:
    """A soft two-note acknowledgement."""
    def tone(freq, ms):
        t = np.arange(int(sr * ms / 1000)) / sr
        env = np.minimum(1, t * 80) * np.exp(-t * 9)
        return 0.18 * env * np.sin(2 * np.pi * freq * t)
    return np.concatenate([tone(880, 110), tone(1320, 180)]).astype(np.float32)
