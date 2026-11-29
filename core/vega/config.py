"""Settings loaded from the repo-level .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


@dataclass(frozen=True)
class Config:
    user_name: str
    local_model: str
    ollama_host: str
    cloud_provider: str  # none | anthropic | openai
    cloud_model: str
    cloud_base_url: str | None
    host: str
    port: int
    data_dir: Path


def load_config() -> Config:
    data_dir = Path(os.getenv("VEGA_DATA_DIR", ROOT / "data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    return Config(
        user_name=os.getenv("VEGA_USER_NAME", "sir"),
        local_model=os.getenv("VEGA_LOCAL_MODEL", "qwen3.5:4b"),
        ollama_host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
        cloud_provider=os.getenv("VEGA_CLOUD_PROVIDER", "none").strip().lower(),
        cloud_model=os.getenv("VEGA_CLOUD_MODEL", "claude-sonnet-5-5"),
        cloud_base_url=os.getenv("VEGA_CLOUD_BASE_URL") or None,
        host=os.getenv("VEGA_HOST", "127.0.0.1"),
        port=int(os.getenv("VEGA_PORT", "7777")),
        data_dir=data_dir,
    )
