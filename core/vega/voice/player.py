"""VEGA's speaker, run as its own process:  python -m vega.voice.player

Core sends audio over stdin and this process plays it on the current default
output device. It's a separate process on purpose: when macOS takes a device
away (Bluetooth turned off, headphones unplugged), PortAudio can crash the
process that was using it. Here that costs a restart, which Core does at once,
carrying on from where the audio was cut off.

PortAudio is only used in blocking mode, so Core Audio's real-time thread never
calls into Python.

stdin, binary frames:  kind (1 byte) · id (uint32) · length (uint32) · payload
    A  audio: int16 mono PCM at RATE, played after anything already queued
    F  flush: drop queued audio and go quiet now
    W  warm: open the output stream ahead of the first audio of a reply
    X  (with VEGA_PLAYER_NULL only) behave as if the default device changed
stdout, JSON lines:
    {"ev": "ready", "device": name}
    {"ev": "pos", "id": n, "frames": k}   frames of chunk n heard so far (~10 times a second)
    {"ev": "done", "id": n}               chunk n has finished playing
    {"ev": "device-changed"}              about to exit; restart on the new device
    {"ev": "error", "msg": text}
"""

import collections
import json
import os
import struct
import sys
import threading
import time

RATE = 24000
BLOCK = 480               # frames per write: 20 ms
LATENCY = "low"           # ~130 ms on built-in speakers; a bigger request gave ~460 ms
IDLE_CLOSE_S = 15.0       # close the stream after this long with nothing to play
START_GRACE_S = 6.0       # a device may take this long to start (monitors, Bluetooth waking up)
STALL_S = 1.5             # once started, no progress for this long means the device is gone
POLL_S = 0.15             # how often to check the default device
HEADER = struct.Struct("<cII")

EXIT_DEVICE_CHANGED = 0
EXIT_OPEN_FAILED = 2
EXIT_STALLED = 70


def emit(**event) -> None:
    try:
        sys.stdout.write(json.dumps(event) + "\n")
        sys.stdout.flush()
    except (BrokenPipeError, ValueError):
        os._exit(0)  # Core is gone


class NullStream:
    """Stands in for the sound card in tests: consumes audio in real time, plays nothing."""

    def __init__(self, samplerate, channels, dtype, latency):
        self.latency = 0.1
        self._cap = 2048
        self._level = float(self._cap)  # like PortAudio: starts full of silence
        self._t = time.monotonic()
        self.active = False

    def _drain(self):
        now = time.monotonic()
        if self.active:
            self._level = max(0.0, self._level - (now - self._t) * RATE)
        self._t = now

    @property
    def write_available(self):
        self._drain()
        return int(self._cap - self._level)

    def write(self, data):
        self._drain()
        self._level += len(data) // 2

    def start(self):
        self._drain()
        self.active = True

    def abort(self):
        self._level, self.active = 0.0, False

    def close(self):
        self.active = False


class Player:
    def __init__(self, null: bool):
        self.null = null
        self.cond = threading.Condition()
        self.queue: collections.deque[tuple[int, bytes]] = collections.deque()
        self.flushes = 0
        self.warm = False
        self.closed = False
        self.progress = time.monotonic()  # last time playback moved forward
        self.stall_limit = START_GRACE_S
        self.playing = False
        if null:
            self.device = 0
            self.stream_cls = NullStream
        else:
            from . import coreaudio

            coreaudio.own_notification_thread()
            before = coreaudio.default_device()
            import sounddevice as sd  # starts PortAudio, which reads the device list now

            self.device = coreaudio.default_device()
            if self.device != before:
                self.device_changed()
            self.stream_cls = sd.RawOutputStream
            self.coreaudio = coreaudio

    # ---- threads ---------------------------------------------------------
    def read_stdin(self) -> None:
        src = sys.stdin.buffer
        while True:
            head = src.read(HEADER.size)
            if len(head) < HEADER.size:
                break
            kind, chunk_id, length = HEADER.unpack(head)
            payload = src.read(length) if length else b""
            with self.cond:
                if kind == b"A":
                    self.queue.append((chunk_id, payload))
                elif kind == b"F":
                    self.queue.clear()
                    self.flushes += 1
                elif kind == b"W":
                    self.warm = True
                elif kind == b"X" and self.null:
                    self.device_changed()
                self.cond.notify()
        with self.cond:
            self.closed = True
            self.cond.notify()

    def watch(self) -> None:
        """Exit when the default device changes, or when playback stalls (a dead device)."""
        while True:
            time.sleep(POLL_S)
            if not self.null and self.coreaudio.default_device() != self.device:
                self.device_changed()
            if self.playing and time.monotonic() - self.progress > self.stall_limit:
                emit(ev="error", msg="audio output stalled")
                os._exit(EXIT_STALLED)

    def device_changed(self) -> None:
        emit(ev="device-changed")
        os._exit(EXIT_DEVICE_CHANGED)

    # ---- playback (main thread) ------------------------------------------
    def open(self):
        try:
            stream = self.stream_cls(samplerate=RATE, channels=1, dtype="int16", latency=LATENCY)
            stream.start()
            return stream
        except Exception as e:
            emit(ev="error", msg=f"can't open the speaker: {e}")
            os._exit(EXIT_OPEN_FAILED)

    def run(self) -> None:
        name = "" if self.null else self.coreaudio.device_name(self.device)
        emit(ev="ready", device=name)
        stream = None
        cap = 0                 # the stream's buffer size in frames, learnt as it drains
        written = 0             # frames written to the stream since it was (re)started
        last_buffered = 0
        drained_at = None       # when the buffer last ran empty
        chunks: collections.deque[tuple[int, int, int]] = collections.deque()  # id, start, end frame
        current: tuple[int, bytes, int] | None = None  # id, pcm, byte offset still to write
        flushes = self.flushes
        idle_since = time.monotonic()

        while True:
            with self.cond:
                if self.flushes != flushes:
                    flushes = self.flushes
                    current = None
                    chunks.clear()
                    if stream is not None:
                        stream.abort()
                        stream.start()
                        written, last_buffered, drained_at = 0, 0, None
                if current is None and self.queue:
                    chunk_id, pcm = self.queue.popleft()
                    current = (chunk_id, pcm, 0)
                    self.progress = time.monotonic()
                    chunks.append((chunk_id, written, written + len(pcm) // 2))
                if current is None and not chunks:
                    self.playing = False
                    if self.closed:
                        break
                    if not (self.warm and stream is None):
                        self.warm = False
                        if stream is not None and time.monotonic() - idle_since > IDLE_CLOSE_S:
                            stream.close()
                            stream = None
                        self.cond.wait(0.5 if stream is not None else None)
                        continue
                self.warm = False

            if stream is None:
                stream = self.open()
                # A new stream starts with its buffer full of silence, so its size
                # shows up only as that drains.
                cap = stream.write_available
                self.stall_limit = START_GRACE_S
                self.progress = time.monotonic()
                written, last_buffered, drained_at = 0, 0, None
                if current is not None:
                    chunks.clear()
                    chunks.append((current[0], 0, len(current[1]) // 2))
                continue

            self.playing = True
            if current is not None and stream.write_available >= BLOCK:
                chunk_id, pcm, offset = current
                block = pcm[offset:offset + BLOCK * 2]
                stream.write(block)
                written += len(block) // 2
                offset += len(block)
                current = None if offset >= len(pcm) else (chunk_id, pcm, offset)
                drained_at = None
            elif current is not None:
                time.sleep(0.004)

            # What has been heard: written, minus what's still buffered or in flight to the speaker.
            available = stream.write_available
            if available > cap:
                if cap and available - cap >= BLOCK:
                    self.stall_limit = STALL_S  # the device has started taking audio
                cap = available
                self.progress = time.monotonic()
            buffered = cap - available
            if buffered < last_buffered:
                self.progress = time.monotonic()  # the device is taking audio
            last_buffered = buffered
            hardware = max(0.0, stream.latency - cap / RATE)  # beyond the buffer: driver and device
            if buffered == 0 and current is None:
                drained_at = drained_at or time.monotonic()
                self.progress = time.monotonic()
                in_flight = max(0.0, hardware - (time.monotonic() - drained_at)) * RATE
            else:
                in_flight = hardware * RATE
            heard = written - buffered - in_flight
            while chunks and heard >= chunks[0][2]:
                emit(ev="done", id=chunks.popleft()[0])
            if chunks and heard > chunks[0][1]:
                self._report(chunks[0][0], int(heard - chunks[0][1]))
            if not chunks and current is None:
                idle_since = time.monotonic()
            elif current is None:
                time.sleep(0.01)  # just waiting for the tail to play out

    _last_report = 0.0

    def _report(self, chunk_id: int, frames: int) -> None:
        now = time.monotonic()
        if now - self._last_report >= 0.1:
            self._last_report = now
            emit(ev="pos", id=chunk_id, frames=frames)


def main() -> None:
    player = Player(null=os.getenv("VEGA_PLAYER_NULL") == "1")
    threading.Thread(target=player.read_stdin, daemon=True, name="stdin").start()
    threading.Thread(target=player.watch, daemon=True, name="watch").start()
    player.run()


if __name__ == "__main__":
    main()
