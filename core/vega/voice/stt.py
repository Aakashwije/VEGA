"""Speech-to-text with faster-whisper (CPU, int8; no PyTorch needed)."""

from pathlib import Path

import numpy as np

# Phrases Whisper tends to invent from noise or silence.
HALLUCINATIONS = {
    "", "you", "thank you", "thanks", "thank you for watching", "thanks for watching",
    "bye", "okay", "so", "uh", "um", "hmm", "the", "subtitles by the amara.org community",
}


class STT:
    def __init__(self, model: str, models_dir: Path):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            model, device="cpu", compute_type="int8", cpu_threads=4,
            download_root=str(models_dir / "whisper"),
        )

    def transcribe(self, audio: np.ndarray, prompt: str | None = None) -> str:
        segments, _ = self.model.transcribe(
            audio, language="en", beam_size=1, vad_filter=True,
            condition_on_previous_text=False, initial_prompt=prompt,
        )
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
        if text.lower().strip(" .,!?") in HALLUCINATIONS:
            return ""
        return text
