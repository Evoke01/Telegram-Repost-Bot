"""
Multi-AI provider abstraction layer.

Supports Groq, Mistral, Google Gemini, and NVIDIA NIM with unified interface
and automatic health tracking per provider.
"""

import asyncio
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from logger import logger


# ─── Health Tracking ──────────────────────────────────────────

@dataclass
class ProviderHealth:
    """Tracks consecutive errors per provider; auto-disables for cooldown."""

    max_consecutive_errors: int = 3
    cooldown_seconds: float = 300.0  # 5 minutes
    _consecutive_errors: int = field(default=0, init=False)
    _disabled_until: float = field(default=0.0, init=False)

    def record_success(self) -> None:
        self._consecutive_errors = 0

    def record_failure(self) -> None:
        self._consecutive_errors += 1
        if self._consecutive_errors >= self.max_consecutive_errors:
            self._disabled_until = time.monotonic() + self.cooldown_seconds
            logger.warning(
                "Provider disabled for %.0fs after %d consecutive errors",
                self.cooldown_seconds,
                self._consecutive_errors,
            )

    @property
    def is_healthy(self) -> bool:
        if self._consecutive_errors < self.max_consecutive_errors:
            return True
        if time.monotonic() >= self._disabled_until:
            self._consecutive_errors = 0
            return True
        return False


# ─── Abstract Provider ────────────────────────────────────────

class AIProvider(ABC):
    """Base class for all AI text providers."""

    name: str
    health: ProviderHealth

    @abstractmethod
    async def rewrite(
        self,
        text: str,
        system_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> str | None:
        """Return rewritten text, 'SKIP', or None on failure."""
        ...


# ─── Groq Provider ────────────────────────────────────────────

class GroqProvider(AIProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str = "llama-3.1-8b-instant") -> None:
        self.model = model
        self.health = ProviderHealth()
        from groq import AsyncGroq
        self.client = AsyncGroq(api_key=api_key)

    async def rewrite(
        self,
        text: str,
        system_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> str | None:
        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content
            self.health.record_success()
            return (content or "").strip()
        except Exception:
            logger.exception("Groq provider failed")
            self.health.record_failure()
            return None


# ─── Mistral Provider ─────────────────────────────────────────

class MistralProvider(AIProvider):
    name = "mistral"

    def __init__(self, api_key: str, model: str = "mistral-small-latest") -> None:
        self.model = model
        self.health = ProviderHealth()
        self.api_key = api_key

    async def rewrite(
        self,
        text: str,
        system_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> str | None:
        try:
            from mistralai import Mistral
            client = Mistral(api_key=self.api_key)
            response = await client.chat.complete_async(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            content = response.choices[0].message.content
            self.health.record_success()
            return (content or "").strip()
        except Exception:
            logger.exception("Mistral provider failed")
            self.health.record_failure()
            return None


# ─── Google Gemini Provider ────────────────────────────────────

class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-1.5-flash") -> None:
        self.model = model
        self.health = ProviderHealth()
        self.api_key = api_key

    async def rewrite(
        self,
        text: str,
        system_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> str | None:
        try:
            from google import genai
            client = genai.Client(api_key=self.api_key)
            response = await asyncio.to_thread(
                client.models.generate_content,
                model=self.model,
                contents=f"{system_prompt}\n\n---\n\nRewrite this post:\n\n{text}",
                config=genai.types.GenerateContentConfig(
                    temperature=temperature,
                    max_output_tokens=max_tokens,
                ),
            )
            content = response.text
            self.health.record_success()
            return (content or "").strip()
        except Exception:
            logger.exception("Gemini provider failed")
            self.health.record_failure()
            return None


# ─── NVIDIA NIM Provider ──────────────────────────────────────

class NvidiaProvider(AIProvider):
    """
    NVIDIA NIM API provider (OpenAI-compatible).
    Uses https://integrate.api.nvidia.com/v1 as base URL.
    Supports models like meta/llama-3.1-8b-instruct, nvidia/llama-3.1-nemotron-70b-instruct.
    """
    name = "nvidia"
    BASE_URL = "https://integrate.api.nvidia.com/v1"

    def __init__(self, api_key: str, model: str = "meta/llama-3.1-8b-instruct") -> None:
        self.model = model
        self.api_key = api_key
        self.health = ProviderHealth()

    async def rewrite(
        self,
        text: str,
        system_prompt: str,
        temperature: float = 0.4,
        max_tokens: int = 900,
    ) -> str | None:
        try:
            import httpx
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": text},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.BASE_URL}/chat/completions",
                    json=payload,
                    headers=headers,
                )
                resp.raise_for_status()
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                self.health.record_success()
                return (content or "").strip()
        except Exception:
            logger.exception("NVIDIA NIM provider failed")
            self.health.record_failure()
            return None
