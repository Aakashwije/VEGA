"""Speech-to-text with faster-whisper (CPU int8 by default; no PyTorch needed).

VEGA_STT_DEVICE=cuda runs it on an NVIDIA GPU, a Jetson's included, when
CTranslate2 was built with CUDA (the pip wheels for ARM64 are CPU-only).
"""

from pathlib import Path

import numpy as np

# Phrases Whisper tends to invent from noise or silence.
HALLUCINATIONS = {
    "", "you", "thank you", "thanks", "thank you for watching", "thanks for watching",
    "bye", "okay", "so", "uh", "um", "hmm", "the", "subtitles by the amara.org community",
}


class STT:
    def __init__(self, model: str, models_dir: Path, device: str = "cpu"):
        from faster_whisper import WhisperModel

        root = str(models_dir / "whisper")
        if device == "cuda":
            try:
                self.model = WhisperModel(model, device="cuda", compute_type="int8_float16", download_root=root)
                return
            except (RuntimeError, ValueError):
                pass  # no CUDA in this CTranslate2 build: fall back to the CPU
        self.model = WhisperModel(model, device="cpu", compute_type="int8", download_root=root)

    def transcribe(self, audio: np.ndarray, prompt: str | None = None) -> str:
        segments, _ = self.model.transcribe(
            audio, language="en", beam_size=1, vad_filter=True,
            condition_on_previous_text=False, initial_prompt=prompt,
        )
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.6).strip()
        if text.lower().strip(" .,!?") in HALLUCINATIONS:
            return ""
        return text
