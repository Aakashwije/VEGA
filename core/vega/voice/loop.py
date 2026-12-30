"""The voice loop: wake word → listen → think → speak, with barge-in.

Modes
  sleeping   mic on, waiting for "Hey Vega" (if the wake word is enabled)
  listening  the next utterance is a command (after the wake word, push-to-talk,
             or the short follow-up window after VEGA finishes speaking)

While VEGA is talking, loud speech interrupts it (barge-in) and becomes the
next command. Use headphones for the cleanest barge-in; on speakers the
threshold is raised so VEGA doesn't interrupt itself.
"""

import re
import threading
import time
from typing import Callable

from ..config import Config
from .audio import Mic, Segmenter
from .stt import STT
from .tts import TTS, SentenceBuffer

LISTEN_WINDOW = 8.0     # seconds to start talking after the wake word / push-to-talk
FOLLOW_UP_WINDOW = 5.0  # seconds after a reply in which no wake word is needed
NORMAL_MARGIN = 12.0    # dB above the noise floor that counts as speech
BARGE_MARGIN = 24.0     # stricter while VEGA is speaking, so it doesn't hear itself
COMMAND_PROMPT = "A voice command to VEGA, a personal assistant on a computer."

# Whisper's usual spellings of "Vega" without a prompt.
WAKE_VARIANTS = ["vega", "vegas", "vaga", "bega", "veiga", "vayga", "vegah", "vika", "vegga"]


def wake_pattern(word: str) -> re.Pattern:
    names = sorted({word, *(WAKE_VARIANTS if word == "vega" else [])}, key=len, reverse=True)
    return re.compile(rf"\b(?:(?:hey|hi|ok|okay|yo)[\s,]+)?(?:{'|'.join(map(re.escape, names))})\b[\s,.!?]*",
                      re.IGNORECASE)


class VoiceLoop:
    def __init__(self, cfg: Config, submit: Callable[[str], None], on_state: Callable[[dict], None]):
        self.cfg = cfg
        self.submit = submit
        self.on_state = on_state
        self.wake = wake_pattern(cfg.wake_word)
        self.wake_enabled = cfg.wake_on_start
        self.tts = TTS(cfg.tts_engine, cfg.tts_voice, cfg.say_voice, cfg.models_dir)
        self.stt: STT | None = None
        self.mic: Mic | None = None

        self.mode = "sleeping"
        self.deadline = 0.0
        self.state = "off"
        self._speak_turn = False      # speak the reply currently streaming?
        self._muted_turn = False      # user barged in; ignore the rest of this reply
        self._awaiting_voice = False  # the next turn came from the mic
        self._was_speaking = False
        self._sentences = SentenceBuffer()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._stt_lock = threading.Lock()
        # Load speech recognition now, not on the first push-to-talk.
        threading.Thread(target=self._load_stt, daemon=True, name="vega-stt-load").start()

    # ---- control (any thread) ----------------------------------------------
    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="vega-voice")
        self._thread.start()

    def stop(self) -> None:
        """Shut down: release the mic and the speaker helpers."""
        self._stop.set()
        self.tts.close()

    def set_wake(self, enabled: bool) -> None:
        self.wake_enabled = enabled
        if enabled:
            self.start()
        self._publish()

    def push_to_talk(self) -> None:
        self.tts.stop()
        self._listen(LISTEN_WINDOW)
        self.start()

    def stop_speaking(self) -> None:
        self.tts.stop()
        self._muted_turn = True

    def status(self) -> dict:
        return {
            "type": "voice", "state": self.state, "wake": self.wake_enabled,
            "wake_word": self.cfg.wake_word, "tts": self.tts.label, "stt": self.cfg.stt_model,
        }

    # ---- events from the brain (event-loop thread) -------------------------
    def on_event(self, ev: dict) -> None:
        t = ev.get("type")
        if t == "user":
            self._speak_turn = self._awaiting_voice or self.cfg.speak_all
            self._awaiting_voice = False
            self._muted_turn = False
            self._sentences = SentenceBuffer()
            if self._speak_turn:
                self.tts.warm()  # open the speaker while the brain thinks
        elif not self._speak_turn or self._muted_turn:
            return
        elif t == "token":
            for s in self._sentences.feed(ev["text"]):
                self.tts.say(s)
        elif t == "segment":
            self._sentences = SentenceBuffer()  # drop a pre-tool preamble mid-sentence
        elif t == "approval_request":
            self.tts.say("I need your permission for that. It's on screen.")
        elif t == "done":
            for s in self._sentences.flush():
                self.tts.say(s)
            self._speak_turn = False
            if not self.tts.speaking and self.state == "thinking":
                self._listen(FOLLOW_UP_WINDOW)  # nothing to say (e.g. an error)

    # ---- internals ---------------------------------------------------------
    def _set_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self._publish()

    def _publish(self) -> None:
        self.on_state(self.status())

    def _listen(self, window: float) -> None:
        self.mode = "listening"
        self.deadline = time.monotonic() + window
        self._set_state("listening")

    def _idle_state(self) -> str:
        return "sleeping" if self.wake_enabled else "ready"

    def _idle_without_wake(self, speaking: bool) -> bool:
        return not (self.wake_enabled or speaking or self.mode == "listening"
                    or self._awaiting_voice or self._speak_turn)

    def _load_stt(self) -> None:
        with self._stt_lock:
            if self.stt is None:
                try:
                    self.stt = STT(self.cfg.stt_model, self.cfg.models_dir, self.cfg.stt_device)
                except Exception:
                    pass  # _run reports it if voice is actually used

    def _run(self) -> None:
        self._set_state("loading")
        try:
            self._load_stt()
            if self.stt is None:
                self.stt = STT(self.cfg.stt_model, self.cfg.models_dir, self.cfg.stt_device)
            self.mic = Mic()
            self.mic.start()
        except Exception as e:  # MicUnavailable, or STT failing to load
            self.mic = None
            self.on_state({**self.status(), "state": "error", "error": str(e)})
            self.state = "off"
            return
        seg = Segmenter()
        idle_since = time.monotonic()
        if self.mode == "listening":
            # The mic is live only now: give the full window from here.
            self.deadline = max(self.deadline, time.monotonic() + LISTEN_WINDOW / 2)
            self._set_state("listening")
        else:
            self._set_state(self._idle_state())

        try:
            while not self._stop.is_set():
                if self.mic.failed:
                    self.on_state({**self.status(), "state": "error", "error": self.mic.error})
                    break
                frame = self.mic.read(0.3)
                speaking = self.tts.speaking
                now = time.monotonic()

                # Reply just finished: brief follow-up window, no wake word needed.
                if self._was_speaking and not speaking:
                    self.mic.drain()
                    seg.reset()
                    self._listen(FOLLOW_UP_WINDOW)
                self._was_speaking = speaking
                if speaking:
                    self._set_state("speaking")
                elif self.mode == "listening" and now > self.deadline and not seg.active:
                    self.mode = "sleeping"
                    self._set_state(self._idle_state())
                if self._idle_without_wake(speaking):
                    if now - idle_since > 3:
                        break  # release the mic until the next push-to-talk
                else:
                    idle_since = now
                if frame is None:
                    continue

                # Push-to-talk only (no wake word): don't transcribe while idle.
                if not self.wake_enabled and self.mode != "listening" and not speaking:
                    continue

                event, audio = seg.feed(frame, BARGE_MARGIN if speaking else NORMAL_MARGIN)
                if event == "start" and speaking:
                    self.stop_speaking()              # barge-in
                    self._listen(LISTEN_WINDOW)
                elif event == "start" and self.mode == "listening":
                    self.deadline = now + 15          # keep listening while they talk
                elif event == "end" and audio is not None:
                    self._handle(audio)
        finally:
            self.mic.stop()
            self.mic = None
            self._set_state("off")

    def _handle(self, audio) -> None:
        command_mode = self.mode == "listening"
        if command_mode:
            self._set_state("transcribing")
        text = self.stt.transcribe(audio, prompt=COMMAND_PROMPT if command_mode else None)

        if not command_mode:
            m = self.wake.search(text) if self.wake_enabled else None
            if not m:
                return
            text = text[m.end():].strip(" ,.!?")
            if len(text.split()) < 2:  # just "Hey Vega": acknowledge and listen
                self.tts.chime()
                self._listen(LISTEN_WINDOW)
                return

        if not text:
            if command_mode:
                self._listen(max(1.0, self.deadline - time.monotonic()))
            return
        self.mode = "sleeping"
        self._set_state("thinking")
        self._awaiting_voice = True
        self.submit(text)
