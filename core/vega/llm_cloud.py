"""Pluggable cloud brain for deep thinking. Swap providers via .env."""

import os
from typing import Iterator, Protocol

from .config import Config


class CloudLLM(Protocol):
    label: str

    def stream(self, system: str, messages: list[dict]) -> Iterator[str]: ...

    def see(self, prompt: str, jpeg_b64: str) -> str: ...


class AnthropicLLM:
    def __init__(self, model: str):
        import anthropic

        self.client = anthropic.Anthropic()
        self.model = model
        self.label = f"Claude · {model}"

    def stream(self, system, messages):
        with self.client.messages.stream(
            model=self.model, max_tokens=8192, system=system, messages=messages
        ) as s:
            yield from s.text_stream

    def see(self, prompt, jpeg_b64):
        msg = self.client.messages.create(model=self.model, max_tokens=1024, messages=[{
            "role": "user",
            "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": jpeg_b64}},
                {"type": "text", "text": prompt},
            ],
        }])
        return "".join(b.text for b in msg.content if b.type == "text")


class OpenAICompatLLM:
    def __init__(self, model: str, base_url: str | None):
        import openai

        self.client = openai.OpenAI(base_url=base_url)
        self.model = model
        self.label = model

    def stream(self, system, messages):
        resp = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, *messages],
            stream=True,
        )
        for chunk in resp:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content

    def see(self, prompt, jpeg_b64):
        resp = self.client.chat.completions.create(model=self.model, messages=[{
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{jpeg_b64}"}},
                {"type": "text", "text": prompt},
            ],
        }])
        return resp.choices[0].message.content or ""


def make_cloud(cfg: Config) -> CloudLLM | None:
    if cfg.cloud_provider == "anthropic" and os.getenv("ANTHROPIC_API_KEY"):
        return AnthropicLLM(cfg.cloud_model)
    if cfg.cloud_provider == "openai" and os.getenv("OPENAI_API_KEY"):
        return OpenAICompatLLM(cfg.cloud_model, cfg.cloud_base_url)
    return None
