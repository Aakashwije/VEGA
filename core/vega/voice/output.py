"""Core's side of the speaker: hands audio to the player process and keeps it alive.

If the player exits (default device changed, or PortAudio crashed because a
device vanished), a new one starts straight away and whatever hadn't been
heard yet is sent again, starting a moment before the point it was cut off.
"""

import itertools
import json
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass

import numpy as np

from .player import HEADER, RATE

CORE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESUME_BACK_S = 0.3   # replay this much before the cut so no word is lost
QUICK_DEATH_S = 3.0   # a player that dies sooner than this after starting counts as failing
MAX_FAILURES = 3      # then drop the pending audio rather than retry forever


@dataclass
class _Chunk:
    pcm: bytes
    heard: int = 0  # frames already played


class AudioOut:
    def __init__(self, env: dict[str, str] | None = None, on_error=None):
        self._env = {**os.environ, **(env or {})}
        self._on_error = on_error or (lambda msg: None)
        self._lock = threading.RLock()
        self._ids = itertools.count(1)
        self._pending: dict[int, _Chunk] = {}  # in play order
        self._proc: subprocess.Popen | None = None
        self._started_at = 0.0
        self._failures = 0
        self._closing = False
        self.device = ""
        self.ready = threading.Event()  # the current player is up
        self.restarts = 0      # for tests and diagnostics
        self.resumed_from: list[int] = []

    # ---- public (any thread) ----------------------------------------------
    def start(self) -> None:
        """Start the player now, so the first reply doesn't wait for it."""
        with self._lock:
            self._ensure()

    def play(self, samples: np.ndarray, pause_s: float = 0.0) -> int:
        """Queue float samples at RATE (followed by `pause_s` of silence); returns the chunk id."""
        pcm = to_pcm(samples, pause_s)
        with self._lock:
            chunk_id = next(self._ids)
            self._pending[chunk_id] = _Chunk(pcm)
            if self._ensure():
                self._send(b"A", chunk_id, pcm)
            return chunk_id

    def warm(self) -> None:
        """Open the output stream now; a reply is on its way."""
        with self._lock:
            if self._ensure():
                self._send(b"W")

    def flush(self) -> None:
        """Stop at once and forget everything queued."""
        with self._lock:
            self._pending.clear()
            if self._proc and self._proc.poll() is None:
                self._send(b"F")

    @property
    def busy(self) -> bool:
        return bool(self._pending)

    def close(self) -> None:
        with self._lock:
            self._closing = True
            proc, self._proc = self._proc, None
        if proc and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)

    # ---- internals ---------------------------------------------------------
    def _ensure(self) -> bool:
        """Make sure a player is running (lock held). False if none could be started."""
        if self._closing:
            return False
        if self._proc and self._proc.poll() is None:
            return True
        try:
            self._proc = subprocess.Popen(
                [sys.executable, "-m", "vega.voice.player"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env={**self._env, "PYTHONPATH": CORE_DIR}, cwd=CORE_DIR,
            )
        except OSError as e:
            self._on_error(f"couldn't start the audio player: {e}")
            return False
        self._started_at = time.monotonic()
        self.ready.clear()
        threading.Thread(target=self._read_events, args=(self._proc,), daemon=True,
                         name="vega-audio-events").start()
        return True

    def _send(self, kind: bytes, chunk_id: int = 0, payload: bytes = b"") -> None:
        proc = self._proc
        if not proc or not proc.stdin:
            return
        try:
            proc.stdin.write(HEADER.pack(kind, chunk_id, len(payload)) + payload)
            proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass  # it's exiting; _read_events restarts it and resends

    def _read_events(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("ev")
            with self._lock:
                if kind == "done":
                    self._pending.pop(ev["id"], None)
                elif kind == "pos" and ev["id"] in self._pending:
                    self._pending[ev["id"]].heard = ev["frames"]
                elif kind == "ready":
                    self.device = ev.get("device", "")
                    self.ready.set()
                elif kind == "error":
                    self._on_error(ev.get("msg", "audio error"))
        code = proc.wait()
        self._restart_after(proc, code)

    def _restart_after(self, proc: subprocess.Popen, code: int) -> None:
        with self._lock:
            if self._closing or proc is not self._proc:
                return
            self._proc = None
            changed = code == 0  # the default device changed: expected, restart at once
            if changed or time.monotonic() - self._started_at > QUICK_DEATH_S:
                self._failures = 0
            else:
                self._failures += 1
            if self._failures >= MAX_FAILURES:
                self._failures = 0
                self._pending.clear()  # don't stay "speaking" when nothing can be heard
                self._on_error("audio output keeps failing; skipping the rest of this reply")
                return
            if not self._pending and not changed:
                return  # start again when there's something to say
            delay = 0.0 if changed else 0.2 * self._failures
        if delay:
            time.sleep(delay)
        with self._lock:
            if self._closing or self._proc is not None or not self._ensure():
                return
            if self._pending:
                self.restarts += 1
            first = True
            for chunk_id, chunk in self._pending.items():
                if first and chunk.heard:
                    back = max(0, chunk.heard - int(RESUME_BACK_S * RATE))
                    self.resumed_from.append(back)
                    chunk.pcm, chunk.heard = chunk.pcm[back * 2:], 0
                first = False
                self._send(b"A", chunk_id, chunk.pcm)


def to_pcm(samples: np.ndarray, pause_s: float = 0.0) -> bytes:
    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    if pause_s > 0:
        audio = np.concatenate([audio, np.zeros(int(pause_s * RATE), dtype=np.float32)])
    return (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
