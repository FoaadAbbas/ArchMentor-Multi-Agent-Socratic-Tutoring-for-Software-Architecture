"""Provider-agnostic LLM wrapper.

Supported providers (selected through environment variables, see ``.env.example``):

* ``gemini``  - Google Gemini REST API      (GEMINI_API_KEY, GEMINI_MODEL)
* ``openai``  - OpenAI-compatible REST API  (OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL)
* ``ollama``  - local Ollama server         (OLLAMA_BASE_URL, OLLAMA_MODEL)
* ``mock``    - no network; agents fall back to their deterministic rule-based logic

``LLM_PROVIDER=auto`` (default) picks Gemini if a Gemini key is present, then OpenAI,
otherwise mock mode -- so the application is runnable with zero configuration.
Plain ``httpx`` is used instead of vendor SDKs to keep the dependency footprint small.
"""

from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Dict, Optional

import httpx

try:  # python-dotenv is optional at import time
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))
except ImportError:  # pragma: no cover
    pass

logger = logging.getLogger("archmentor.llm")


class LLMError(RuntimeError):
    """Raised when the configured provider fails or returns unusable output."""


@dataclass
class LLMConfig:
    provider: str
    model: str
    api_key: Optional[str]
    base_url: Optional[str]
    temperature: float
    timeout: float

    @classmethod
    def from_env(cls) -> "LLMConfig":
        requested = os.getenv("LLM_PROVIDER", "auto").strip().lower()
        gemini_key = os.getenv("GEMINI_API_KEY", "").strip() or None
        openai_key = os.getenv("OPENAI_API_KEY", "").strip() or None

        provider = requested
        if requested == "auto":
            provider = "gemini" if gemini_key else "openai" if openai_key else "mock"
        if provider == "gemini" and not gemini_key:
            logger.warning("LLM_PROVIDER=gemini but GEMINI_API_KEY is empty -> mock mode")
            provider = "mock"
        if provider == "openai" and not openai_key:
            logger.warning("LLM_PROVIDER=openai but OPENAI_API_KEY is empty -> mock mode")
            provider = "mock"
        if provider not in {"gemini", "openai", "ollama", "mock"}:
            logger.warning("Unknown LLM_PROVIDER '%s' -> mock mode", requested)
            provider = "mock"

        temperature = float(os.getenv("LLM_TEMPERATURE", "0.4"))
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "60"))
        if provider == "gemini":
            return cls(provider, os.getenv("GEMINI_MODEL", "gemini-2.5-flash"), gemini_key,
                       "https://generativelanguage.googleapis.com/v1beta", temperature, timeout)
        if provider == "openai":
            return cls(provider, os.getenv("OPENAI_MODEL", "gpt-4o-mini"), openai_key,
                       os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
                       temperature, timeout)
        if provider == "ollama":
            return cls(provider, os.getenv("OLLAMA_MODEL", "llama3.1"), None,
                       os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/"),
                       temperature, timeout)
        return cls("mock", "rule-based", None, None, temperature, timeout)


class LLMClient:
    """Small synchronous client exposing ``complete`` and ``complete_json``."""

    def __init__(self, config: Optional[LLMConfig] = None) -> None:
        self.config = config or LLMConfig.from_env()

    # ------------------------------------------------------------------ #
    @property
    def provider(self) -> str:
        return self.config.provider

    @property
    def is_mock(self) -> bool:
        return self.config.provider == "mock"

    def describe(self) -> str:
        return "mock (rule-based)" if self.is_mock else f"{self.provider}:{self.config.model}"

    # ------------------------------------------------------------------ #
    def complete(self, system: str, prompt: str, json_mode: bool = False) -> str:
        if self.is_mock:
            raise LLMError("Mock mode: no LLM configured")
        try:
            if self.provider == "gemini":
                return self._gemini(system, prompt, json_mode)
            if self.provider == "openai":
                return self._openai(system, prompt, json_mode)
            return self._ollama(system, prompt, json_mode)
        except httpx.HTTPError as exc:
            raise LLMError(f"{self.provider} request failed: {exc}") from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self.provider} returned an unexpected payload: {exc}") from exc

    def complete_json(self, system: str, prompt: str) -> Dict[str, Any]:
        raw = self.complete(system, prompt, json_mode=True)
        return extract_json(raw)

    # ------------------------------------------------------------------ #
    def _gemini(self, system: str, prompt: str, json_mode: bool) -> str:
        cfg = self.config
        body: Dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": cfg.temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        resp = httpx.post(
            f"{cfg.base_url}/models/{cfg.model}:generateContent",
            headers={"x-goog-api-key": cfg.api_key or "", "Content-Type": "application/json"},
            json=body,
            timeout=cfg.timeout,
        )
        resp.raise_for_status()
        parts = resp.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts)

    def _openai(self, system: str, prompt: str, json_mode: bool) -> str:
        cfg = self.config
        body: Dict[str, Any] = {
            "model": cfg.model,
            "temperature": cfg.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        resp = httpx.post(
            f"{cfg.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {cfg.api_key}"},
            json=body,
            timeout=cfg.timeout,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def _ollama(self, system: str, prompt: str, json_mode: bool) -> str:
        cfg = self.config
        body: Dict[str, Any] = {
            "model": cfg.model,
            "stream": False,
            "options": {"temperature": cfg.temperature},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        if json_mode:
            body["format"] = "json"
        resp = httpx.post(f"{cfg.base_url}/api/chat", json=body, timeout=cfg.timeout)
        resp.raise_for_status()
        return resp.json()["message"]["content"]


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_json(raw: str) -> Dict[str, Any]:
    """Parse a JSON object from raw model output (tolerates code fences and chatter)."""
    candidates = [raw.strip()]
    fenced = _FENCE.search(raw)
    if fenced:
        candidates.append(fenced.group(1).strip())
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            return parsed
    raise LLMError("Model output did not contain a valid JSON object")


@lru_cache(maxsize=1)
def get_llm_client() -> LLMClient:
    client = LLMClient()
    logger.info("ArchMentor LLM provider: %s", client.describe())
    return client
