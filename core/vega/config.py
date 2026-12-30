"""Settings loaded from the repo-level .env file."""

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Config:
    user_name: str
    address: str  # how VEGA addresses the user, e.g. "sir"; defaults to their name
    local_model: str
    keep_alive: str  # how long Ollama keeps models loaded after the last request
    num_ctx: int     # context window for every local call; a different size reloads the model
    ollama_host: str
    cloud_provider: str  # none | anthropic | openai
    cloud_model: str
    cloud_base_url: str | None
    host: str
    port: int
    data_dir: Path
    # voice
    wake_on_start: bool
    wake_word: str
    stt_model: str
    stt_device: str  # cpu | cuda (faster-whisper; CUDA needs a CTranslate2 build with it, e.g. on a Jetson)
    tts_engine: str  # kokoro | say
    tts_voice: str   # Kokoro voice id
    say_voice: str   # system voice, the fallback: a macOS voice name, or an espeak-ng voice on Linux
    speak_all: bool  # also speak replies to typed messages
    # web
    search_backends: tuple[str, ...]  # ddgs engines, tried in order; empty = no web search
    vision: str  # local | cloud | off: which model looks at the screen
    embed_model: str  # Ollama embedding model for memory search; empty = off
    # briefing
    city: str            # home city for weather
    briefing: bool       # speak a briefing on the first voice request of the morning
    briefing_until: int  # hour after which the morning briefing is skipped

    @property
    def models_dir(self) -> Path:
        return self.data_dir / "models"


def _on(name: str, default: str = "off") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "on", "true", "yes"}


def _list(value: str) -> tuple[str, ...]:
    items = tuple(x.strip().lower() for x in value.split(",") if x.strip())
    return () if items in {("none",), ("off",)} else items


def load_config() -> Config:
    data_dir = Path(os.getenv("VEGA_DATA_DIR", ROOT / "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    user_name = os.getenv("VEGA_USER_NAME", "sir")
    return Config(
        user_name=user_name,
        address=os.getenv("VEGA_ADDRESS", "").strip() or user_name,
        local_model=os.getenv("VEGA_LOCAL_MODEL", "qwen3.5:4b"),
        keep_alive=os.getenv("VEGA_KEEP_ALIVE", "4h").strip(),
        num_ctx=int(os.getenv("VEGA_NUM_CTX", "8192")),
        ollama_host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        cloud_provider=os.getenv("VEGA_CLOUD_PROVIDER", "none").strip().lower(),
        cloud_model=os.getenv("VEGA_CLOUD_MODEL", "claude-sonnet-5-5"),
        cloud_base_url=os.getenv("VEGA_CLOUD_BASE_URL") or None,
        host=os.getenv("VEGA_HOST", "127.0.0.1"),
        port=int(os.getenv("VEGA_PORT", "7777")),
        data_dir=data_dir,
        wake_on_start=_on("VEGA_WAKE_WORD_ON_START"),
        wake_word=os.getenv("VEGA_WAKE_WORD", "vega").strip().lower(),
        stt_model=os.getenv("VEGA_STT_MODEL", "base.en"),
        stt_device=os.getenv("VEGA_STT_DEVICE", "cpu").strip().lower(),
        tts_engine=os.getenv("VEGA_TTS", "kokoro").strip().lower(),
        tts_voice=os.getenv("VEGA_TTS_VOICE", "bm_george"),
        say_voice=os.getenv("VEGA_SAY_VOICE", "Daniel" if sys.platform == "darwin" else "en-gb"),
        speak_all=_on("VEGA_SPEAK_ALL"),
        search_backends=_list(os.getenv("VEGA_SEARCH", "duckduckgo,google,yahoo")),
        vision=os.getenv("VEGA_VISION", "local").strip().lower(),
        embed_model=os.getenv("VEGA_EMBED_MODEL", "nomic-embed-text").strip(),
        city=os.getenv("VEGA_CITY", "").strip(),
        briefing=_on("VEGA_BRIEFING", "on"),
        briefing_until=int(os.getenv("VEGA_BRIEFING_UNTIL", "12")),
    )
