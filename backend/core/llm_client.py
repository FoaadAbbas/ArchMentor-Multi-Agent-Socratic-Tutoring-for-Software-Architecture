"""Provider-agnostic LLM wrapper.

Supported providers (selected through environment variables, see ``.env.example``):

* ``gemini``     - Google Gemini REST API      (GEMINI_API_KEY, GEMINI_MODEL)
* ``groq``       - Groq OpenAI-compatible API  (GROQ_API_KEY, GROQ_MODEL)
* ``openai``     - OpenAI-compatible REST API  (OPENAI_API_KEY, OPENAI_MODEL, OPENAI_BASE_URL)
* ``openrouter`` - OpenRouter REST API         (OPENROUTER_API_KEY, OPENROUTER_MODEL)
* ``ollama``     - local Ollama server         (OLLAMA_BASE_URL, OLLAMA_MODEL)
* ``mock``       - no network; agents fall back to their deterministic rule-based logic

``LLM_PROVIDER=auto`` (default) checks GEMINI_API_KEY -> GROQ_API_KEY -> OPENAI_API_KEY ->
OPENROUTER_API_KEY -> mock, so the application is runnable with zero configuration.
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
from typing import Any, Dict, List, Optional, Tuple

import httpx

try:  # python-dotenv is optional at import time
    from dotenv import load_dotenv

    load_dotenv(os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))
except ImportError:  # pragma: no cover
    pass

logger = logging.getLogger("sage.llm")

_PROVIDER_BASE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}

_PROVIDER_DEFAULT_MODELS = {
    "gemini": "gemini-4-neon",
    "groq": "llama-3.3-70b-versatile",
    "openai": "gpt-4o-mini",
    "openrouter": "meta-llama/llama-3.3-70b-instruct:free",
    "ollama": "llama3.1",
}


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
        groq_key = os.getenv("GROQ_API_KEY", "").strip() or None
        openai_key = os.getenv("OPENAI_API_KEY", "").strip() or None
        openrouter_key = os.getenv("OPENROUTER_API_KEY", "").strip() or None

        provider = requested
        if requested == "auto":
            if gemini_key:
                provider = "gemini"
            elif groq_key:
                provider = "groq"
            elif openai_key:
                provider = "openai"
            elif openrouter_key:
                provider = "openrouter"
            else:
                provider = "mock"

        key_map = {
            "gemini": gemini_key,
            "groq": groq_key,
            "openai": openai_key,
            "openrouter": openrouter_key,
        }
        if provider in key_map and not key_map[provider]:
            logger.warning("LLM_PROVIDER=%s but its API key is empty -> mock mode", provider)
            provider = "mock"
        if provider not in {"gemini", "groq", "openai", "openrouter", "ollama", "mock"}:
            logger.warning("Unknown LLM_PROVIDER '%s' -> mock mode", requested)
            provider = "mock"

        temperature = float(os.getenv("LLM_TEMPERATURE", "0.4"))
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))
        if provider == "gemini":
            model = os.getenv("GEMINI_MODEL", _PROVIDER_DEFAULT_MODELS["gemini"]).strip() or _PROVIDER_DEFAULT_MODELS["gemini"]
            return cls(provider, model, gemini_key, _PROVIDER_BASE_URLS["gemini"], temperature, timeout)
        if provider == "groq":
            model = os.getenv("GROQ_MODEL", _PROVIDER_DEFAULT_MODELS["groq"]).strip() or _PROVIDER_DEFAULT_MODELS["groq"]
            return cls(provider, model, groq_key, _PROVIDER_BASE_URLS["groq"], temperature, timeout)
        if provider == "openai":
            model = os.getenv("OPENAI_MODEL", _PROVIDER_DEFAULT_MODELS["openai"]).strip() or _PROVIDER_DEFAULT_MODELS["openai"]
            base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
            return cls(provider, model, openai_key, base_url, temperature, timeout)
        if provider == "openrouter":
            model = os.getenv("OPENROUTER_MODEL", _PROVIDER_DEFAULT_MODELS["openrouter"]).strip() or _PROVIDER_DEFAULT_MODELS["openrouter"]
            return cls(provider, model, openrouter_key, _PROVIDER_BASE_URLS["openrouter"], temperature, timeout)
        if provider == "ollama":
            model = os.getenv("OLLAMA_MODEL", _PROVIDER_DEFAULT_MODELS["ollama"]).strip() or _PROVIDER_DEFAULT_MODELS["ollama"]
            base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
            return cls(provider, model, None, base_url, temperature, timeout)
        return cls("mock", "rule-based", None, None, temperature, timeout)

    @classmethod
    def from_override(
        cls, provider: str, api_key: Optional[str] = None, model: Optional[str] = None
    ) -> "LLMConfig":
        """Build a request-scoped config from explicit BYOK headers."""
        clean_provider = (provider or "").strip().lower()
        clean_key = (api_key or "").strip() or None
        clean_model = (model or "").strip() or None
        temperature = float(os.getenv("LLM_TEMPERATURE", "0.4"))
        timeout = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))

        if clean_provider == "mock":
            return cls("mock", "rule-based", None, None, temperature, timeout)
        if clean_provider not in {"gemini", "groq", "openai", "openrouter"}:
            raise ValueError(f"Unsupported LLM override provider: '{provider}'")
        if not clean_key:
            raise ValueError(f"API key is required for provider '{clean_provider}'")

        chosen_model = clean_model or _PROVIDER_DEFAULT_MODELS[clean_provider]
        if clean_provider == "openai":
            base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        else:
            base_url = _PROVIDER_BASE_URLS[clean_provider]
        return cls(clean_provider, chosen_model, clean_key, base_url, temperature, timeout)


class LLMClient:
    """Small synchronous client exposing ``complete`` and ``complete_json``."""

    def __init__(self, config: Optional[LLMConfig] = None) -> None:
        self.config = config or LLMConfig.from_env()
        self.configured_model = self.config.model
        # Runtime status so the UI can tell "configured" apart from "actually working".
        self.last_ok: Optional[float] = None
        self.last_error: Optional[str] = None
        self.last_error_at: Optional[float] = None
        # Circuit breaker & per-model fallback state
        self.cooldown_seconds = float(os.getenv("LLM_COOLDOWN_SECONDS", "60"))
        self._cooldown_until = 0.0
        self._model_cooldowns: Dict[str, float] = {}
        self._gemini_candidates: Optional[List[str]] = None
        self._gemini_candidates_at: float = 0.0
        self.last_tried: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------ #
    @property
    def provider(self) -> str:
        return self.config.provider

    @property
    def is_mock(self) -> bool:
        return self.config.provider == "mock"

    def describe(self) -> str:
        """Human-friendly label, e.g. 'Gemini 4 Neon' or 'Groq · llama-3.3-70b-versatile'."""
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
            "tried_models": self.last_tried[-6:],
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
    def complete(
        self,
        system: str,
        prompt: str,
        json_mode: bool = False,
        force: bool = False,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        if self.is_mock:
            raise LLMError("Mock mode: no LLM configured")
        if not force and time.time() < self._cooldown_until:
            raise LLMError(f"{self.provider} skipped: cooling down after a recent failure")

        if self.provider != "gemini":
            return self._complete_single(system, prompt, json_mode, images=images)
        return self._complete_gemini_with_fallback(system, prompt, json_mode, force, images=images)

    def _complete_single(
        self,
        system: str,
        prompt: str,
        json_mode: bool,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        try:
            text = self._dispatch(system, prompt, json_mode, images=images)
        except httpx.HTTPError as exc:
            msg = f"{self.provider} request failed: {_describe_http_error(exc)}"
            self.last_tried = [{"model": self.config.model, "ok": False, "error": msg}]
            raise self._fail(msg) from exc
        except (KeyError, IndexError, TypeError) as exc:
            msg = f"{self.provider} returned an unexpected payload: {exc}"
            self.last_tried = [{"model": self.config.model, "ok": False, "error": msg}]
            raise self._fail(msg) from exc
        self._mark_ok(self.config.model)
        self.last_tried = [{"model": self.config.model, "ok": True, "error": None}]
        return text

    def _complete_gemini_with_fallback(
        self,
        system: str,
        prompt: str,
        json_mode: bool,
        force: bool,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        now = time.time()
        current = self.config.model
        tried: List[Dict[str, Any]] = []

        # If current model is not cooling down (or probe forced it), try it first.
        if force or self._model_cooldowns.get(current, 0.0) <= now:
            try:
                text = self._dispatch(system, prompt, json_mode, model_override=current, images=images)
                self._mark_ok(current)
                self.last_tried = [{"model": current, "ok": True, "error": None}]
                return text
            except httpx.HTTPStatusError as exc:
                err_msg = _describe_http_error(exc)
                status = exc.response.status_code
                tried.append({"model": current, "ok": False, "error": err_msg})
                if status not in {404, 429, 503}:
                    self.last_tried = tried
                    raise self._fail(f"gemini request failed: {err_msg}") from exc
                self._put_model_on_cooldown(current, status, err_msg)
            except httpx.TimeoutException as exc:
                err_msg = str(exc) or "request timed out"
                tried.append({"model": current, "ok": False, "error": err_msg})
                self._model_cooldowns[current] = time.time() + self.cooldown_seconds
            except httpx.HTTPError as exc:
                err_msg = _describe_http_error(exc)
                self.last_tried = [{"model": current, "ok": False, "error": err_msg}]
                raise self._fail(f"gemini request failed: {err_msg}") from exc
            except (KeyError, IndexError, TypeError) as exc:
                err_msg = f"gemini returned an unexpected payload: {exc}"
                self.last_tried = [{"model": current, "ok": False, "error": err_msg}]
                raise self._fail(err_msg) from exc

        # Build up to 5 alternative models not currently on cooldown.
        candidates = self._list_gemini_candidates()
        now = time.time()
        tried_names = {t["model"] for t in tried} | {current}
        available = [
            m for m in candidates
            if m not in tried_names and self._model_cooldowns.get(m, 0.0) <= now
        ]
        batch = available[:5]
        # Ensure at least one flash-lite model is in the batch if available (often has separate free quota).
        if not any("lite" in m.lower() for m in batch):
            lite = next((m for m in available[5:] if "lite" in m.lower()), None)
            if lite:
                if len(batch) >= 5:
                    batch = [*batch[:4], lite]
                else:
                    batch.append(lite)

        fallback_timeout = min(self.config.timeout, 15.0)
        for alt in batch:
            try:
                text = self._dispatch(
                    system, prompt, json_mode, model_override=alt, timeout_override=fallback_timeout, images=images
                )
                logger.warning(
                    "Gemini model '%s' unavailable; switching to '%s'. Set GEMINI_MODEL to pin a model.",
                    current, alt,
                )
                self.config.model = alt
                self._mark_ok(alt)
                tried.append({"model": alt, "ok": True, "error": None})
                self.last_tried = tried
                return text
            except httpx.HTTPStatusError as exc:
                err_msg = _describe_http_error(exc)
                status = exc.response.status_code
                tried.append({"model": alt, "ok": False, "error": err_msg})
                if status in {401, 403}:
                    self.last_tried = tried
                    raise self._fail(f"gemini request failed: {err_msg}") from exc
                self._put_model_on_cooldown(alt, status, err_msg)
            except httpx.TimeoutException as exc:
                err_msg = str(exc) or "request timed out"
                tried.append({"model": alt, "ok": False, "error": err_msg})
                self._model_cooldowns[alt] = time.time() + self.cooldown_seconds
            except (httpx.HTTPError, KeyError, IndexError, TypeError) as exc:
                err_msg = _describe_http_error(exc)
                tried.append({"model": alt, "ok": False, "error": err_msg})

        self.last_tried = tried
        last_err = tried[-1]["error"] if tried else "No Gemini models available"
        raise self._fail(f"gemini request failed: {last_err}")

    def _put_model_on_cooldown(self, model: str, status: int, err_msg: str) -> None:
        long_ban = status == 404 or "limit: 0" in err_msg.lower()
        duration = 300.0 if long_ban else self.cooldown_seconds
        self._model_cooldowns[model] = time.time() + duration

    def _mark_ok(self, model: str) -> None:
        self.last_ok = time.time()
        self.last_error = None
        self._cooldown_until = 0.0
        self._model_cooldowns.pop(model, None)

    def _dispatch(
        self,
        system: str,
        prompt: str,
        json_mode: bool,
        model_override: Optional[str] = None,
        timeout_override: Optional[float] = None,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        if self.provider == "gemini":
            return self._gemini(system, prompt, json_mode, model_override, timeout_override, images)
        if self.provider in {"openai", "groq", "openrouter"}:
            return self._openai(system, prompt, json_mode, model_override, timeout_override, images)
        return self._ollama(system, prompt, json_mode, model_override, timeout_override)

    def _fail(self, message: str) -> LLMError:
        self.last_error = message
        self.last_error_at = time.time()
        self._cooldown_until = self.last_error_at + self.cooldown_seconds
        logger.warning(message)
        return LLMError(message)

    def _list_gemini_candidates(self) -> List[str]:
        now = time.time()
        if self._gemini_candidates is not None and (now - self._gemini_candidates_at) < 600.0:
            return self._gemini_candidates
        cfg = self.config
        try:
            resp = httpx.get(
                f"{cfg.base_url}/models",
                headers={"x-goog-api-key": cfg.api_key or ""},
                params={"pageSize": 200},
                timeout=min(cfg.timeout, 10.0),
            )
            resp.raise_for_status()
            models = resp.json().get("models", [])
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Could not list Gemini models: %s", exc)
            return []
        ranked = rank_gemini_models(models)
        if not ranked:
            logger.warning("No Gemini model supporting generateContent was found for this key")
        self._gemini_candidates = ranked
        self._gemini_candidates_at = now
        return ranked

    def complete_json(
        self,
        system: str,
        prompt: str,
        force: bool = False,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> Dict[str, Any]:
        raw = self.complete(system, prompt, json_mode=True, force=force, images=images)
        return extract_json(raw)

    # ------------------------------------------------------------------ #
    def _gemini(
        self,
        system: str,
        prompt: str,
        json_mode: bool,
        model_override: Optional[str] = None,
        timeout_override: Optional[float] = None,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        cfg = self.config
        model = model_override or cfg.model
        parts: List[Dict[str, Any]] = [{"text": prompt}]
        if images:
            for mime, b64 in images:
                parts.append({"inlineData": {"mimeType": mime, "data": b64}})
        body: Dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": cfg.temperature},
        }
        if json_mode:
            body["generationConfig"]["responseMimeType"] = "application/json"
        resp = httpx.post(
            f"{cfg.base_url}/models/{model}:generateContent",
            headers={"x-goog-api-key": cfg.api_key or "", "Content-Type": "application/json"},
            json=body,
            timeout=timeout_override or cfg.timeout,
        )
        resp.raise_for_status()
        out_parts = resp.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in out_parts)

    def _openai(
        self,
        system: str,
        prompt: str,
        json_mode: bool,
        model_override: Optional[str] = None,
        timeout_override: Optional[float] = None,
        images: Optional[List[Tuple[str, str]]] = None,
    ) -> str:
        cfg = self.config
        headers = {"Authorization": f"Bearer {cfg.api_key}"}
        if self.provider == "openrouter":
            headers["HTTP-Referer"] = "https://sage-architecture.vercel.app"
            headers["X-Title"] = "S.A.G.E"
        user_content: Any = prompt
        if images:
            user_content = [
                {"type": "text", "text": prompt},
                *[
                    {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                    for mime, b64 in images
                ],
            ]
        body: Dict[str, Any] = {
            "model": model_override or cfg.model,
            "temperature": cfg.temperature,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_content},
            ],
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        resp = httpx.post(
            f"{cfg.base_url}/chat/completions",
            headers=headers,
            json=body,
            timeout=timeout_override or cfg.timeout,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]

    def _ollama(
        self,
        system: str,
        prompt: str,
        json_mode: bool,
        model_override: Optional[str] = None,
        timeout_override: Optional[float] = None,
    ) -> str:
        cfg = self.config
        body: Dict[str, Any] = {
            "model": model_override or cfg.model,
            "stream": False,
            "options": {"temperature": cfg.temperature},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        if json_mode:
            body["format"] = "json"
        resp = httpx.post(
            f"{cfg.base_url}/api/chat",
            json=body,
            timeout=timeout_override or cfg.timeout,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"]


def friendly_model_name(provider: str, model: str) -> str:
    """'gemini-4-neon' -> 'Gemini 4 Neon'; groq/openrouter show provider · model."""
    if provider == "gemini":
        words = [w for w in re.split(r"[-_\s]+", model.removeprefix("models/")) if w]
        return " ".join(w.capitalize() for w in words) or "Gemini"
    if provider == "groq":
        return f"Groq · {model}"
    if provider == "openrouter":
        return f"OpenRouter · {model}"
    return f"{provider}:{model}"


_EXCLUDED_MODEL_WORDS = (
    "embedding", "embed", "aqa", "tts", "image", "vision", "audio", "live",
    "veo", "imagen", "learnlm", "gemma", "robotics", "computer-use", "deep-research",
)


def rank_gemini_models(models: List[Dict[str, Any]]) -> List[str]:
    """Rank text models from a Gemini `models.list` response (best candidate first)."""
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
            any(k in lowered for k in ("flash", "neon", "hydrogen")),
            "lite" not in lowered,
            not any(tag in lowered for tag in ("preview", "exp")),
            "latest" not in lowered,
            version,
        )
        candidates.append((score, name))
    candidates.sort(reverse=True)
    return [name for _, name in candidates]


def pick_gemini_model(models: List[Dict[str, Any]]) -> Optional[str]:
    """Choose the top text model from a Gemini `models.list` response."""
    ranked = rank_gemini_models(models)
    return ranked[0] if ranked else None


def _describe_http_error(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        try:
            payload = exc.response.json()
            msg = payload.get("error", {}).get("message")
            if isinstance(msg, str) and msg.strip():
                clean = " ".join(msg.split())[:600]
                return f"HTTP {status}: {clean}"
        except ValueError:
            pass
        text = " ".join(exc.response.text.split())[:600]
        return f"HTTP {status}: {text}"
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
    logger.info("S.A.G.E LLM provider: %s", client.describe())
    return client
