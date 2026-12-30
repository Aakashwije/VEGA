"""Text-to-speech: Kokoro (local neural voice) with the system voice as fallback
(macOS `say`; espeak-ng or spd-say on Linux).

Replies stream in token by token. They're cut into speakable pieces as they
arrive (the first at a comma, so VEGA starts talking sooner), each piece is
synthesized while the one before it plays, and the audio goes to the player
process (see output.py), which survives audio devices coming and going.
stop() cuts speech off at once, which is what makes barge-in work.
"""

import queue
import re
import subprocess
import threading
import time
from pathlib import Path

from .audio import chime_samples
from .output import AudioOut

KOKORO_FILES = ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin")

# Pauses after a piece, by how it ends. Kokoro trims silence, so this is the gap you hear.
SENTENCE_PAUSE = 0.22
CLAUSE_PAUSE = 0.1

# Read the way a person would say them, not symbol by symbol.
SPOKEN = [
    (re.compile(r"(\d)\s*°\s*C\b"), r"\1 degrees"),
    (re.compile(r"(\d)\s*°\s*F\b"), r"\1 degrees Fahrenheit"),
    (re.compile(r"°"), " degrees"),
    (re.compile(r"(\d)\s*%"), r"\1 percent"),
    (re.compile(r"\s&\s"), " and "),
    (re.compile(r"\be\.g\.,?", re.IGNORECASE), "for example,"),
    (re.compile(r"\bi\.e\.,?", re.IGNORECASE), "that is,"),
    (re.compile(r"\betc\.", re.IGNORECASE), "et cetera."),
    (re.compile(r"\bvs\.?(?=\s)", re.IGNORECASE), "versus"),
    (re.compile(r"(\d)\s*km/h\b"), r"\1 kilometres per hour"),
    (re.compile(r"[\U0001F000-\U0001FAFF☀-➿️‍]"), ""),
]


def speakable(text: str) -> str:
    """Strip markdown and other things that sound bad read aloud."""
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "the link", text)
    text = re.sub(r"~\s*(?=\d)", "about ", text)
    text = re.sub(r"[*_#>|~]+", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)
    for pattern, spoken in SPOKEN:
        text = pattern.sub(spoken, text)
    return re.sub(r"\s+", " ", text).strip()


ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "mt", "vs", "approx", "no",
                 "inc", "ltd", "co", "e.g", "i.e", "fig", "dept", "est", "a.m", "p.m"}
SENTENCE_END = re.compile(r"[.!?…]+[\"')\]]*(\s+)")
CLAUSE_END = re.compile(r"(?:[,;:]|\s[—–-])(\s+)")
FIRST_CLAUSE_WORDS = 4   # start speaking at the first comma once there are this many words
MAX_PIECE = 220          # never make the voice wait for an endless sentence


class SentenceBuffer:
    """Collects streamed tokens and releases speakable pieces.

    Whole sentences, except that the first piece of a reply may end at a comma,
    which gets the voice going a sentence earlier.
    """

    def __init__(self):
        self.buf = ""
        self.first = True

    def feed(self, text: str) -> list[str]:
        # Code is shown, not read: drop finished blocks, hold back an unfinished one.
        self.buf = re.sub(r"```.*?```", " ", self.buf + text, flags=re.DOTALL)
        head, fence, tail = self.buf.partition("```")
        pieces = []
        while (cut := self._cut(head)) is not None:
            piece, head = head[:cut].strip(), head[cut:]
            if piece:
                pieces.append(piece)
                self.first = False
        self.buf = head + fence + tail
        return pieces

    def flush(self) -> list[str]:
        rest, self.buf = self.buf.partition("```")[0].strip(), ""
        return [rest] if rest else []

    def _cut(self, text: str) -> int | None:
        """Where the next piece ends in `text`, or None if it isn't finished yet."""
        newline = text.find("\n")
        for m in SENTENCE_END.finditer(text):
            if newline != -1 and newline < m.start():
                break
            if not _is_abbreviation(text, m.start()):
                return m.end()
        if newline != -1:
            return newline + 1
        if self.first:
            for m in CLAUSE_END.finditer(text):
                if len(text[:m.start()].split()) >= FIRST_CLAUSE_WORDS:
                    return m.end()
        if len(text) > MAX_PIECE:
            window = text[:MAX_PIECE]
            if clauses := list(CLAUSE_END.finditer(window)):
                return clauses[-1].end()
            space = window.rfind(" ")
            return space + 1 if space > 0 else MAX_PIECE
        return None


def _is_abbreviation(text: str, dot: int) -> bool:
    """Is the full stop at `dot` part of "Mr.", "e.g.", "J." and the like rather than a sentence end?"""
    if text[dot] != ".":
        return False
    word = re.search(r"([\w.]+)$", text[:dot])
    if not word:
        return False
    w = word.group(1)
    if w.isdigit() and not text[:dot - len(w)].strip():
        return True  # "1." starting a numbered item
    return w.lower() in ABBREVIATIONS or (len(w) == 1 and w.isupper())


def pause_after(piece: str) -> float:
    end = piece.rstrip("\"')] ")[-1:]
    if end in ".!?…":
        return SENTENCE_PAUSE
    if end in ",;:—–-":
        return CLAUSE_PAUSE
    return 0.1


class TTS:
    def __init__(self, engine: str, voice: str, say_voice: str, models_dir: Path, speed: float = 1.05):
        self.say_voice = say_voice
        self.voice = voice
        self.speed = speed
        self.kokoro = None
        self.errors: list[str] = []
        kdir = models_dir / "kokoro"
        if engine == "kokoro" and all((kdir / f).exists() for f in KOKORO_FILES):
            from kokoro_onnx import Kokoro

            self.kokoro = Kokoro(str(kdir / KOKORO_FILES[0]), str(kdir / KOKORO_FILES[1]))
            self._style = self.kokoro.get_voice_style(voice)
            self._phonemizer = _Phonemizer(self.kokoro, "en-gb" if voice.startswith("b") else "en-us")
        self.engine = "kokoro" if self.kokoro else "say"

        self.out = AudioOut(on_error=self._note_error)
        self.out.start()  # ready before the first reply

        self._q: queue.Queue[tuple[int, str]] = queue.Queue()
        self._gen = 0
        self._busy: dict[int, int] = {}  # generation -> pieces being synthesized
        self._last_active = 0.0
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        target = self._synth_worker if self.kokoro else self._say_worker
        threading.Thread(target=target, daemon=True, name="vega-tts").start()

    @property
    def label(self) -> str:
        if self.kokoro:
            return f"Kokoro · {self.voice}"
        from .. import system

        return f"{system.host.voice_label} · {self.say_voice}"

    @property
    def speaking(self) -> bool:
        # The grace period covers the hand-off from synthesis to the player.
        # Work left over from before a stop() doesn't count.
        return (self._busy.get(self._gen, 0) > 0 or not self._q.empty() or self.out.busy
                or bool(self._proc and self._proc.poll() is None)
                or time.monotonic() - self._last_active < 0.3)

    def say(self, text: str) -> None:
        text = speakable(text)
        if text:
            self._q.put((self._gen, text))

    def warm(self) -> None:
        """A spoken reply is coming: get the speaker ready."""
        if self.kokoro:
            self.out.warm()

    def chime(self) -> None:
        self.out.play(chime_samples())

    def stop(self) -> None:
        self._gen += 1
        self._last_active = 0.0
        while not self._q.empty():
            try:
                self._q.get_nowait()
            except queue.Empty:
                break
        self.out.flush()
        if self._proc and self._proc.poll() is None:
            self._proc.terminate()

    def close(self) -> None:
        self.stop()
        self.out.close()

    def _note_error(self, msg: str) -> None:
        self.errors = [*self.errors[-9:], msg]

    def _working(self, gen: int, delta: int) -> None:
        with self._lock:
            self._busy[gen] = self._busy.get(gen, 0) + delta
            if self._busy[gen] <= 0:
                del self._busy[gen]
            if gen == self._gen:
                self._last_active = time.monotonic()

    def synthesize(self, text: str):
        """Audio samples (24 kHz float32) for `text`."""
        phonemes = self._phonemizer(text)
        if not phonemes:
            return None
        samples, _ = self.kokoro.create(phonemes, voice=self._style, speed=self.speed, is_phonemes=True)
        return samples

    def _synth_worker(self) -> None:
        try:
            self.synthesize("Ready.")  # the first run of the model is slow; get it out of the way
        except Exception as e:
            self._note_error(f"voice warm-up failed: {e}")
        while True:
            gen, text = self._q.get()
            if gen != self._gen:
                continue
            self._working(gen, 1)
            try:
                samples = self.synthesize(text)
                if samples is not None and gen == self._gen:
                    self.out.play(samples, pause_after(text))
            except Exception as e:
                self._note_error(f"couldn't voice a sentence: {e}")  # one bad piece shouldn't end the voice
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
        from .. import system

        cmd = system.host.speak_command(self.say_voice, text)
        if cmd is None:
            self._note_error("no voice: run voice-setup for Kokoro, or install espeak-ng")
            return
        try:
            self._proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self._note_error(f"the system voice failed: {e}")
            return
        while self._proc.poll() is None:
            if gen != self._gen:
                self._proc.terminate()
                return
            time.sleep(0.03)


class _Phonemizer:
    """Text to Kokoro phonemes with one long-lived espeak instance.

    kokoro_onnx builds a new espeak backend for every sentence, which reloads
    the library each time: ~0.9 s of a ~1.1 s synthesis on an M2. The output
    is identical.
    """

    def __init__(self, kokoro, lang: str):
        from phonemizer.backend import EspeakBackend
        from phonemizer.separator import default_separator

        self._vocab = kokoro.tokenizer.vocab  # Kokoro() has already pointed phonemizer at its espeak
        self._backend = EspeakBackend(lang, preserve_punctuation=True, with_stress=True)
        self._separator = default_separator

    def __call__(self, text: str) -> str:
        raw = self._backend.phonemize([text.strip()], separator=self._separator, strip=False, njobs=1)[0]
        return "".join(p for p in raw if p in self._vocab).strip()
