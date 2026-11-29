"""Microphone capture and an energy-based voice activity detector."""

import collections
import queue

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
FRAME = 480            # 30 ms at 16 kHz
FRAME_MS = 30


class Mic:
    """Continuous 16 kHz mono capture, delivered as 30 ms float32 frames."""

    def __init__(self):
        self._frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=2000)
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32",
            blocksize=FRAME, callback=self._callback,
        )

    def _callback(self, indata, frames, time, status):
        try:
            self._frames.put_nowait(indata[:, 0].copy())
        except queue.Full:
            pass  # consumer is behind; dropping audio beats blocking the audio thread

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()
        self._stream.close()

    def read(self, timeout: float = 0.5) -> np.ndarray | None:
        try:
            return self._frames.get(timeout=timeout)
        except queue.Empty:
            return None

    def drain(self) -> None:
        while not self._frames.empty():
            self._frames.get_nowait()


def level_db(frame: np.ndarray) -> float:
    return 20 * np.log10(np.sqrt(np.mean(frame * frame)) + 1e-10)


class Segmenter:
    """Splits the frame stream into utterances.

    Speech starts when a few frames rise `margin_db` above an adaptive noise
    floor, and ends after `end_ms` of quiet. feed() returns ("start", None)
    at speech onset and ("end", audio) when an utterance is complete.
    """

    def __init__(self, end_ms=700, preroll_ms=300, max_s=15.0, min_ms=350, onset_frames=3):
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


def chime() -> None:
    """A soft two-note acknowledgement, played without blocking."""
    sr = 24000
    def tone(freq, ms):
        t = np.arange(int(sr * ms / 1000)) / sr
        env = np.minimum(1, t * 80) * np.exp(-t * 9)
        return 0.18 * env * np.sin(2 * np.pi * freq * t)
    sd.play(np.concatenate([tone(880, 110), tone(1320, 180)]).astype(np.float32), sr)
