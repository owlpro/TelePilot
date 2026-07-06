from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import aiohttp

from telepilot.prompts import build_reply_prompt

logger = logging.getLogger(__name__)


@dataclass
class OllamaClient:
    base_url: str
    model: str
    timeout_seconds: int
    max_reply_chars: int
    system_prompt: str

    async def generate_reply(self, message_text: str, memory_context: str | None = None) -> str:
        prompt = build_reply_prompt(
            self.system_prompt,
            message_text,
            self.max_reply_chars,
            memory_context,
        )
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": 0.4, "num_predict": 180},
        }
        timeout = aiohttp.ClientTimeout(total=self.timeout_seconds)
        try:
            async with aiohttp.ClientSession(timeout=timeout) as session:
                async with session.post(f"{self.base_url}/api/generate", json=payload) as resp:
                    resp.raise_for_status()
                    data = await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            logger.exception("Ollama request failed")
            raise RuntimeError("ollama_failed") from exc

        text = str(data.get("response", "")).strip()
        return text[: self.max_reply_chars].strip()
