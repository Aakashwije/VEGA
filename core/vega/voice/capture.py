"""VEGA's microphone, run as its own process:  python -m vega.voice.capture

Writes 16 kHz mono float32 audio to stdout in 30 ms frames, from the current
default input device. A separate process for the same reason as the player:
if macOS takes the device away mid-stream, PortAudio may crash, and only this
process goes down. Core starts a new one on the new device.

Exit codes: 0 the default input changed · 2 the mic couldn't be opened ·
70 the mic stopped delivering audio.
"""

import os
import sys
import threading
import time

RATE = 16000
FRAME = 480                # 30 ms
FRAME_BYTES = FRAME * 4    # float32
POLL_S = 0.15
START_GRACE_S = 6.0        # first audio can take a while (Bluetooth mics switch profile)
STALL_S = 1.5

EXIT_DEVICE_CHANGED = 0
EXIT_OPEN_FAILED = 2
EXIT_STALLED = 70


def main() -> None:
    from . import coreaudio

    coreaudio.own_notification_thread()
    before = coreaudio.default_device(output=False)
    import sounddevice as sd

    device = coreaudio.default_device(output=False)
    if device != before:
        os._exit(EXIT_DEVICE_CHANGED)

    last = [time.monotonic()]
    limit = [START_GRACE_S]

    def watch():
        while True:
            time.sleep(POLL_S)
            if coreaudio.default_device(output=False) != device:
                os._exit(EXIT_DEVICE_CHANGED)
            if time.monotonic() - last[0] > limit[0]:
                sys.stderr.write("microphone stopped delivering audio\n")
                os._exit(EXIT_STALLED)

    threading.Thread(target=watch, daemon=True).start()
    try:
        stream = sd.RawInputStream(samplerate=RATE, channels=1, dtype="float32",
                                   blocksize=FRAME, latency="low")
        stream.start()
    except Exception as e:
        sys.stderr.write(f"can't open the microphone: {e}\n")
        os._exit(EXIT_OPEN_FAILED)

    out = sys.stdout.buffer
    while True:
        data, _overflowed = stream.read(FRAME)  # blocking mode: no callbacks into Python
        last[0] = time.monotonic()
        limit[0] = STALL_S
        try:
            out.write(bytes(data))
            out.flush()
        except (BrokenPipeError, ValueError):
            os._exit(0)  # Core stopped listening


if __name__ == "__main__":
    main()
