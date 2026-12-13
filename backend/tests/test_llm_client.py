"""Tests for the LLM client: model auto-discovery and honest status reporting (no network)."""

import httpx
import pytest

from core import llm_client
from core.llm_client import LLMClient, LLMConfig, LLMError, pick_gemini_model

MODELS = [
    {"name": "models/text-embedding-004", "supportedGenerationMethods": ["embedContent"]},
    {"name": "models/gemini-3.0-pro", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.0-flash", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-3.5-flash-image", "supportedGenerationMethods": ["generateContent"]},
    {"name": "models/gemini-4.0-flash-preview", "supportedGenerationMethods": ["generateContent"]},
]


def gemini_client(model="gemini-2.5-flash"):
    return LLMClient(LLMConfig("gemini", model, "test-key",
                               "https://generativelanguage.googleapis.com/v1beta", 0.2, 5))


def _response(status, url, payload):
    return httpx.Response(status, json=payload, request=httpx.Request("POST", url))


def test_pick_prefers_newest_stable_text_flash_model():
    assert pick_gemini_model(MODELS) == "gemini-3.5-flash"


def test_pick_returns_none_without_generate_content_models():
    assert pick_gemini_model(MODELS[:1]) is None


def test_retired_model_is_replaced_and_call_retried(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        if "gemini-2.5-flash:" in url:
            return _response(404, url, {"error": {"message": "model not found"}})
        return _response(200, url, {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]})

    monkeypatch.setattr(llm_client.httpx, "post", fake_post)
    monkeypatch.setattr(llm_client.httpx, "get", lambda url, **kw: _response(200, url, {"models": MODELS}))

    client = gemini_client()
    assert client.status == "untested"
    assert client.complete_json("sys", "prompt") == {"ok": True}
    assert client.config.model == "gemini-3.5-flash"
    assert client.status == "ok"
    assert len(calls) == 2 and "gemini-3.5-flash:generateContent" in calls[1]
    info = client.status_info()
    assert info["configured_model"] == "gemini-2.5-flash" and info["active_model"] == "gemini-3.5-flash"


def test_failures_are_reported_as_failing(monkeypatch):
    monkeypatch.setattr(llm_client.httpx, "post",
                        lambda url, **kw: _response(403, url, {"error": {"message": "API key not valid"}}))
    client = gemini_client()
    with pytest.raises(LLMError):
        client.complete("sys", "prompt")
    assert client.status == "failing"
    assert "403" in client.status_info()["last_error"]


def test_mock_client_reports_mock():
    client = LLMClient(LLMConfig("mock", "rule-based", None, None, 0.2, 5))
    assert client.status == "mock" and client.status_info()["mock_mode"] is True


def test_friendly_model_name():
    assert gemini_client("gemini-4-neon").describe() == "Gemini 4 Neon"
    assert gemini_client("models/gemini-3.5-flash").describe() == "Gemini 3.5 Flash"


def test_cooldown_skips_llm_after_failure_and_probe_forces_retry(monkeypatch):
    calls = []

    def timeout_post(url, **kwargs):
        calls.append(url)
        raise httpx.ReadTimeout("The read operation timed out")

    monkeypatch.setattr(llm_client.httpx, "post", timeout_post)
    monkeypatch.setattr(llm_client.httpx, "get", lambda url, **kw: _response(200, url, {"models": []}))
    client = gemini_client("gemini-4-neon")
    with pytest.raises(LLMError):
        client.complete("sys", "prompt")
    # second call is skipped instantly (no network) while cooling down
    with pytest.raises(LLMError, match="cooling down"):
        client.complete("sys", "prompt")
    assert len(calls) == 1
    assert "timed out" in client.status_info()["last_error"]
    # the health probe bypasses the cooldown so it always reports reality
    client.probe()
    assert len(calls) == 2


def test_429_quota_falls_back_to_working_flash_lite_model(monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append(url)
        if "gemini-4-neon:" in url:
            return _response(429, url, {"error": {"message": "Quota exceeded, limit: 0"}})
        if "gemini-3.5-flash:" in url:
            return _response(429, url, {"error": {"message": "Rate limit exceeded"}})
        if "gemini-3.5-flash-lite:" in url:
            return _response(200, url, {"candidates": [{"content": {"parts": [{"text": '{"ok": true}'}]}}]})
        return _response(429, url, {"error": {"message": "Quota exceeded"}})

    monkeypatch.setattr(llm_client.httpx, "post", fake_post)
    monkeypatch.setattr(llm_client.httpx, "get", lambda url, **kw: _response(200, url, {"models": MODELS}))

    client = gemini_client("gemini-4-neon")
    assert client.complete_json("sys", "prompt") == {"ok": True}
    assert client.config.model == "gemini-3.5-flash-lite"
    assert client.status == "ok"
    info = client.status_info()
    assert info["active_model"] == "gemini-3.5-flash-lite"
    assert any(t["model"] == "gemini-4-neon" and not t["ok"] for t in info["tried_models"])
    assert any(t["model"] == "gemini-3.5-flash-lite" and t["ok"] for t in info["tried_models"])


def test_403_does_not_try_other_models(monkeypatch):
    post_calls = []
    get_calls = []

    monkeypatch.setattr(
        llm_client.httpx,
        "post",
        lambda url, **kw: (post_calls.append(url), _response(403, url, {"error": {"message": "API key not valid"}}))[1],
    )
    monkeypatch.setattr(
        llm_client.httpx,
        "get",
        lambda url, **kw: (get_calls.append(url), _response(200, url, {"models": MODELS}))[1],
    )

    client = gemini_client("gemini-4-neon")
    with pytest.raises(LLMError):
        client.complete("sys", "prompt")
    assert len(post_calls) == 1
    assert len(get_calls) == 0


def test_groq_and_openrouter_config_and_describe():
    groq_cfg = LLMConfig.from_override("groq", "gsk_test_123")
    assert groq_cfg.provider == "groq"
    assert groq_cfg.base_url == "https://api.groq.com/openai/v1"
    assert groq_cfg.model == "llama-3.3-70b-versatile"
    assert LLMClient(groq_cfg).describe() == "Groq · llama-3.3-70b-versatile"

    or_cfg = LLMConfig.from_override("openrouter", "sk-or-test", "google/gemma-2-9b-it:free")
    assert or_cfg.provider == "openrouter"
    assert or_cfg.base_url == "https://openrouter.ai/api/v1"
    assert or_cfg.model == "google/gemma-2-9b-it:free"
    assert LLMClient(or_cfg).describe() == "OpenRouter · google/gemma-2-9b-it:free"

    with pytest.raises(ValueError):
        LLMConfig.from_override("groq", "")
    with pytest.raises(ValueError):
        LLMConfig.from_override("unknown", "key")
