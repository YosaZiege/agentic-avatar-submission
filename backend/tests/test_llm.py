import json

import pytest

from app.agent.outputs import ExplainOutput
from app.config import Settings
from app.core.llm import (
    GEMINI_OPENAI_URL,
    GROQ_OPENAI_URL,
    OPENROUTER_OPENAI_URL,
    LLMError,
    OllamaLLM,
    OpenAICompatibleLLM,
    _extract_content,
    build_llm,
)
from app.core.structured import complete_json


def _settings(**overrides) -> Settings:
    """Create Settings isolated from any local backend/.env file."""
    return Settings(_env_file=None, **overrides)


def test_auto_selects_ollama_when_no_keys():
    llm = build_llm(_settings(llm_provider="auto"))
    assert isinstance(llm, OllamaLLM)
    assert llm.name == "ollama"


def test_auto_selects_gemini_key():
    llm = build_llm(_settings(llm_provider="auto", gemini_api_key="AIza-test"))
    assert isinstance(llm, OpenAICompatibleLLM)
    assert llm.name == "gemini"
    assert llm.base_url == GEMINI_OPENAI_URL
    assert llm.model == "gemini-2.5-flash"


def test_auto_selects_groq_key():
    llm = build_llm(_settings(llm_provider="auto", groq_api_key="gsk-test"))
    assert isinstance(llm, OpenAICompatibleLLM)
    assert llm.name == "groq"
    assert llm.base_url == GROQ_OPENAI_URL


def test_auto_selects_openrouter_key():
    llm = build_llm(_settings(llm_provider="auto", openrouter_api_key="sk-or-test"))
    assert isinstance(llm, OpenAICompatibleLLM)
    assert llm.name == "openrouter"
    assert llm.base_url == OPENROUTER_OPENAI_URL
    assert llm.model == "openrouter/free"


def test_auto_prefers_openai_over_free_keys():
    llm = build_llm(
        _settings(
            llm_provider="auto",
            openai_api_key="sk-openai",
            gemini_api_key="AIza-test",
        )
    )
    assert isinstance(llm, OpenAICompatibleLLM)
    assert llm.name == "openai"


def test_explicit_provider_requires_key():
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        build_llm(_settings(llm_provider="gemini"))
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        build_llm(_settings(llm_provider="groq"))
    with pytest.raises(LLMError, match="OPENROUTER_API_KEY"):
        build_llm(_settings(llm_provider="openrouter"))


def test_extract_content_handles_null_and_parts():
    assert _extract_content({"choices": [{"message": {"content": None}}]}) == ""
    assert _extract_content({"choices": [{"message": {"content": "hello"}}]}) == "hello"
    assert _extract_content({"message": {"content": "ollama"}}) == "ollama"
    assert (
        _extract_content(
            {"choices": [{"message": {"content": [{"type": "text", "text": "a"}, {"text": "b"}]}}]}
        )
        == "ab"
    )
    assert _extract_content({}) == ""


def _fake_async_client(monkeypatch, response_json, captured):
    class FakeResponse:
        status_code = 200

        def json(self):
            return response_json

        def raise_for_status(self):
            return None

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None, headers=None):
            captured.update(json or {})
            return FakeResponse()

    monkeypatch.setattr("app.core.llm.httpx.AsyncClient", FakeClient)


async def test_openrouter_disables_reasoning_and_survives_null_content(monkeypatch):
    captured = {}
    _fake_async_client(
        monkeypatch, {"choices": [{"message": {"content": None}}]}, captured
    )
    llm = OpenAICompatibleLLM(
        OPENROUTER_OPENAI_URL, "sk-or-test", "openrouter/free", name="openrouter"
    )
    raw = await llm.complete("sys", "user", json_schema={"title": "ExplainOutput"})
    assert raw == ""
    assert captured["reasoning"] == {"enabled": False}


async def test_other_providers_do_not_send_reasoning_flag(monkeypatch):
    captured = {}
    _fake_async_client(
        monkeypatch, {"choices": [{"message": {"content": json.dumps({})}}]}, captured
    )
    llm = OpenAICompatibleLLM("https://api.openai.com/v1", "sk-test", "gpt-4o-mini")
    assert await llm.complete("sys", "user", json_schema={"title": "ExplainOutput"}) == "{}"
    assert "reasoning" not in captured


class _StubLLM:
    name = "stub"

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    async def complete(self, system, user, **kwargs):
        self.calls += 1
        return self.responses.pop(0)


async def test_complete_json_retries_on_none_response():
    llm = _StubLLM([None, json.dumps({"verdict": "clean", "speech": "Looks good."})])
    out = await complete_json(llm, ExplainOutput, "system", "user")
    assert out.verdict == "clean"
    assert llm.calls == 2


async def test_complete_json_reports_empty_response_instead_of_attribute_error():
    llm = _StubLLM([None, None])
    with pytest.raises(ValueError, match="LLM did not return valid ExplainOutput: empty response"):
        await complete_json(llm, ExplainOutput, "system", "user")
    assert llm.calls == 2
