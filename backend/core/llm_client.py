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
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Dict, List, Optional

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
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
        if provider == "gemini":
            # If this model is retired, the client auto-discovers a current one (see _resolve_gemini_model).
            return cls(provider, os.getenv("GEMINI_MODEL", "gemini-4-neon").strip() or "gemini-4-neon", gemini_key,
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
        self.configured_model = self.config.model
        # Runtime status so the UI can tell "configured" apart from "actually working".
        self.last_ok: Optional[float] = None
        self.last_error: Optional[str] = None
        self.last_error_at: Optional[float] = None
        self._model_resolved = False
        # Circuit breaker: after a failure, skip the LLM for a while so requests fall back instantly
        # instead of waiting for another timeout on every agent call.
        self.cooldown_seconds = float(os.getenv("LLM_COOLDOWN_SECONDS", "60"))
        self._cooldown_until = 0.0

    # ------------------------------------------------------------------ #
    @property
    def provider(self) -> str:
        return self.config.provider

    @property
    def is_mock(self) -> bool:
        return self.config.provider == "mock"

    def describe(self) -> str:
        """Human-friendly label, e.g. 'Gemini 4 Neon' for gemini-4-neon."""
        if self.is_mock:
            return "mock (rule-based)"
        return friendly_model_name(self.provider, self.config.model)

    @property
    def status(self) -> str:
        """'mock' | 'untested' | 'ok' | 'failing' -- based on the most recent real call."""
        if self.is_mock:
            return "mock"
        if self.last_ok is None and self.last_error is None:
            return "untested"
        if self.last_error_at is not None and (self.last_ok is None or self.last_error_at > self.last_ok):
            return "failing"
        return "ok"

    def status_info(self) -> Dict[str, Any]:
        return {
            "llm_provider": self.describe(),
            "llm_status": self.status,
            "configured_model": None if self.is_mock else self.configured_model,
            "active_model": None if self.is_mock else self.config.model,
            "last_error": self.last_error if self.status == "failing" else None,
            "mock_mode": self.is_mock,
        }

    def probe(self) -> Dict[str, Any]:
        """Make a tiny real call so the status reflects reality (used by /api/health?probe=true)."""
        if not self.is_mock:
            try:
                self.complete_json("Reply with JSON only.", 'Return {"ok": true}', force=True)
            except LLMError:
                pass
        return self.status_info()

    # ------------------------------------------------------------------ #
    def complete(self, system: str, prompt: str, json_mode: bool = False, force: bool = False) -> str:
        if self.is_mock:
            raise LLMError("Mock mode: no LLM configured")
        if not force and time.time() < self._cooldown_until:
            raise LLMError(f"{self.provider} skipped: cooling down after a recent failure")
        try:
            text = self._dispatch(system, prompt, json_mode)
        except httpx.HTTPStatusError as exc:
            # Retired / unknown Gemini model -> discover a supported one once, then retry.
            if (
                self.provider == "gemini"
                and exc.response.status_code == 404
                and not self._model_resolved
                and self._resolve_gemini_model()
            ):
                try:
                    text = self._dispatch(system, prompt, json_mode)
                except (httpx.HTTPError, KeyError, IndexError, TypeError) as retry_exc:
                    raise self._fail(f"{self.provider} request failed: {_describe_http_error(retry_exc)}") from retry_exc
            else:
                raise self._fail(f"{self.provider} request failed: {_describe_http_error(exc)}") from exc
        except httpx.HTTPError as exc:
            raise self._fail(f"{self.provider} request failed: {exc}") from exc
        except (KeyError, IndexError, TypeError) as exc:
            raise self._fail(f"{self.provider} returned an unexpected payload: {exc}") from exc
        self.last_ok = time.time()
        self._cooldown_until = 0.0
        return text

    def _dispatch(self, system: str, prompt: str, json_mode: bool) -> str:
        if self.provider == "gemini":
            return self._gemini(system, prompt, json_mode)
        if self.provider == "openai":
            return self._openai(system, prompt, json_mode)
        return self._ollama(system, prompt, json_mode)

    def _fail(self, message: str) -> LLMError:
        self.last_error = message
        self.last_error_at = time.time()
        self._cooldown_until = self.last_error_at + self.cooldown_seconds
        logger.warning(message)
        return LLMError(message)

    def _resolve_gemini_model(self) -> bool:
        """Pick a currently available Gemini model (prefers 'flash') when the configured one is gone."""
        self._model_resolved = True
        cfg = self.config
        try:
            resp = httpx.get(
                f"{cfg.base_url}/models",
                headers={"x-goog-api-key": cfg.api_key or ""},
                params={"pageSize": 200},
                timeout=cfg.timeout,
            )
            resp.raise_for_status()
            models = resp.json().get("models", [])
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Could not list Gemini models: %s", exc)
            return False
        chosen = pick_gemini_model(models)
        if not chosen:
            logger.warning("No Gemini model supporting generateContent was found for this key")
            return False
        logger.warning(
            "Gemini model '%s' is unavailable; switching to '%s'. Set GEMINI_MODEL to pin a model.",
            cfg.model, chosen,
        )
        cfg.model = chosen
        return True

    def complete_json(self, system: str, prompt: str, force: bool = False) -> Dict[str, Any]:
        raw = self.complete(system, prompt, json_mode=True, force=force)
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


def friendly_model_name(provider: str, model: str) -> str:
    """'gemini-4-neon' -> 'Gemini 4 Neon'; other providers keep 'provider:model'."""
    if provider == "gemini":
        words = [w for w in re.split(r"[-_\s]+", model.removeprefix("models/")) if w]
        return " ".join(w.capitalize() for w in words) or "Gemini"
    return f"{provider}:{model}"


_EXCLUDED_MODEL_WORDS = ("embedding", "embed", "aqa", "tts", "image", "vision", "audio", "live", "veo", "imagen", "learnlm", "gemma")


def pick_gemini_model(models: List[Dict[str, Any]]) -> Optional[str]:
    """Choose a text model from a Gemini `models.list` response.

    Preference: supports generateContent, is a text model, contains 'flash' (fast/cheap),
    is not a 'lite'/'preview'/'exp' variant; ties broken by the highest version number.
    """
    candidates = []
    for m in models:
        name = str(m.get("name", "")).removeprefix("models/")
        methods = m.get("supportedGenerationMethods") or []
        if not name or "generateContent" not in methods:
            continue
        lowered = name.lower()
        if any(word in lowered for word in _EXCLUDED_MODEL_WORDS):
            continue
        version = tuple(int(n) for n in re.findall(r"\d+", lowered)[:2]) or (0,)
        score = (
            "flash" in lowered,
            "lite" not in lowered,
            not any(tag in lowered for tag in ("preview", "exp")),
            "latest" not in lowered,
            version,
        )
        candidates.append((score, name))
    if not candidates:
        return None
    candidates.sort(reverse=True)
    return candidates[0][1]


def _describe_http_error(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        detail = exc.response.text[:300].replace("\n", " ")
        return f"HTTP {exc.response.status_code}: {detail}"
    return str(exc)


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
