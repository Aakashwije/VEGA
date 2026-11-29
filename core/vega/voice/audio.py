"""Audio in and out: microphone capture, voice activity detection, playback."""

import collections
import queue
import threading

import numpy as np
import sounddevice as sd

SAMPLE_RATE = 16000
FRAME = 480            # 30 ms at 16 kHz
FRAME_MS = 30


class Mic:
    """Continuous 16 kHz mono capture, delivered as 30 ms float32 frames.

    Uses PortAudio's blocking API: CoreAudio fills a C ring buffer, and a
    reader thread waits on it without holding the GIL. (A Python callback
    lost about a third of the audio whenever speech synthesis was busy.)
    """

    def __init__(self):
        self._frames: queue.Queue[np.ndarray] = queue.Queue(maxsize=2000)
        self._stream = sd.InputStream(
            samplerate=SAMPLE_RATE, channels=1, dtype="float32", latency=0.5,
        )
        self._running = threading.Event()
        self._thread = threading.Thread(target=self._reader, daemon=True, name="vega-mic")

    def _reader(self) -> None:
        while self._running.is_set():
            try:
                data, _overflowed = self._stream.read(FRAME)
            except Exception:
                break
            try:
                self._frames.put_nowait(data[:, 0].copy())
            except queue.Full:
                pass  # consumer is far behind; drop rather than grow forever

    def start(self) -> None:
        self._stream.start()
        self._running.set()
        self._thread.start()

    def stop(self) -> None:
        self._running.clear()
        self._thread.join(timeout=1)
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
        self.calibration: list[float] = []  # first ~300 ms set the noise floor
        self.reset()

    def reset(self) -> None:
        self.active = False
        self.hot = 0
        self.quiet = 0
        self.buf: list[np.ndarray] = []
        self.preroll.clear()

    def feed(self, frame: np.ndarray, margin_db: float = 12.0):
        db = level_db(frame)
        if self.calibration is not None:
            self.calibration.append(db)
            if len(self.calibration) >= 10:
                self.floor = float(np.median(self.calibration))
                self.calibration = None
            return None, None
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
            if len(frames) >= self.max_frames:
                # Nobody talks for 15 s without a pause: it was steady noise.
                # Re-learn the floor from it so it stops counting as speech.
                self.floor = float(np.median([level_db(f) for f in frames]))
            self.reset()
            if len(frames) - self.end_frames >= self.min_frames:
                return "end", np.concatenate(frames)
            return "end", None
        return None, None


class Player:
    """One long-lived output stream at the device's native rate.

    A dedicated thread writes to PortAudio's blocking API, so playback never
    waits on the GIL (a Python callback underran, making speech choppy).
    Other threads only queue or clear audio; they never touch the stream.
    """

    BLOCK = 1024  # frames per write, ~23 ms at 44.1 kHz

    def __init__(self):
        self._lock = threading.Lock()
        self._chunks: collections.deque[np.ndarray] = collections.deque()
        self._gen = 0
        self._writing = False
        self._wake = threading.Event()
        self._open()
        threading.Thread(target=self._writer, daemon=True, name="vega-speaker").start()

    def _open(self) -> None:
        dev = sd.query_devices(kind="output")
        self.rate = int(dev["default_samplerate"])
        self.channels = min(2, dev["max_output_channels"])
        self._stream = sd.OutputStream(
            samplerate=self.rate, channels=self.channels, dtype="float32", latency="high",
        )
        self._stream.start()

    def _writer(self) -> None:
        while True:
            with self._lock:
                chunk = self._chunks.popleft() if self._chunks else None
                gen = self._gen
                self._writing = chunk is not None
            if chunk is None:
                self._wake.wait(0.1)
                self._wake.clear()
                continue
            try:
                for i in range(0, len(chunk), self.BLOCK):
                    if gen != self._gen:
                        break  # cleared (stop / barge-in)
                    block = chunk[i:i + self.BLOCK]
                    self._stream.write(np.repeat(block[:, None], self.channels, axis=1))
            except Exception:
                try:  # e.g. the Bluetooth device disconnected or changed
                    self._stream.close()
                    self._open()
                except Exception:
                    pass
            finally:
                with self._lock:
                    self._writing = False

    def play(self, samples: np.ndarray, rate: int) -> None:
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if rate != self.rate:  # resample here so CoreAudio doesn't have to
            n = int(len(samples) * self.rate / rate)
            samples = np.interp(np.linspace(0, len(samples) - 1, n),
                                np.arange(len(samples)), samples).astype(np.float32)
        with self._lock:
            self._chunks.append(samples)
        self._wake.set()

    def clear(self) -> None:
        with self._lock:
            self._chunks.clear()
            self._gen += 1

    @property
    def busy(self) -> bool:
        with self._lock:
            return self._writing or bool(self._chunks)


_player: Player | None = None
_player_lock = threading.Lock()


def player() -> Player:
    global _player
    with _player_lock:
        if _player is None:
            _player = Player()
        return _player


def chime() -> None:
    """A soft two-note acknowledgement, played without blocking."""
    sr = 24000
    def tone(freq, ms):
        t = np.arange(int(sr * ms / 1000)) / sr
        env = np.minimum(1, t * 80) * np.exp(-t * 9)
        return 0.18 * env * np.sin(2 * np.pi * freq * t)
    player().play(np.concatenate([tone(880, 110), tone(1320, 180)]), sr)
