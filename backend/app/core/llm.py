"""LLM providers behind one interface.

The agent only depends on :class:`LLMProvider`. Swap local Ollama for a hosted
endpoint (or the deterministic mock used in tests) without touching the graph.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any, Protocol

import httpx

from ..config import Settings


class LLMError(RuntimeError):
    pass


def _extract_content(payload: Any) -> str:
    """Return assistant text from an OpenAI-compatible or Ollama JSON payload.

    Providers return ``content: null`` when a reasoning model spends the whole
    token budget on hidden reasoning (OpenRouter) or when a response is filtered.
    Normalize that to an empty string so callers never see ``None``.
    """
    if not isinstance(payload, dict):
        return ""
    choices = payload.get("choices")
    message: Any = None
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        message = choices[0].get("message")
    if not isinstance(message, dict):
        message = payload.get("message")
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return ""


class LLMProvider(Protocol):
    name: str

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str: ...


class OllamaLLM:
    name = "ollama"

    def __init__(self, host: str, model: str, timeout: float = 180) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.timeout = timeout

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "stream": False,
            "keep_alive": "15m",
            "options": {
                "temperature": temperature,
                "repeat_penalty": 1.15,
                "num_predict": max_tokens or 768,
            },
        }
        if json_schema is not None:
            # Ollama's basic JSON mode avoids GBNF grammar 500s and string-EOS loops on code;
            # strict schema validation + retry is enforced by structured.complete_json().
            payload["format"] = "json"
        last_exc: httpx.HTTPError | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=self.timeout) as client:
                    resp = await client.post(f"{self.host}/api/chat", json=payload)
                    resp.raise_for_status()
                return _extract_content(resp.json())
            except httpx.HTTPError as exc:
                last_exc = exc
                is_server_err = (
                    isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code >= 500
                )
                if attempt == 0 and is_server_err:
                    continue
                break
        raise LLMError(
            f"Ollama request failed ({self.host}, model={self.model}): "
            f"{type(last_exc).__name__}: {last_exc}"
        ) from last_exc


class OpenAICompatibleLLM:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 180,
        *,
        name: str = "openai",
    ) -> None:
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
        }
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        if json_schema is not None:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": json_schema.get("title", "output"), "schema": json_schema},
            }
        if self.name == "openrouter":
            # openrouter/free may route to reasoning models that spend the entire
            # max_tokens budget thinking and return content: null. Disable reasoning
            # so the short structured JSON answer fits in the budget.
            payload["reasoning"] = {"enabled": False}
        headers = {"Authorization": f"Bearer {self.api_key}"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await self._post_with_retry(client, payload, headers)
                if resp.status_code == 400 and json_schema is not None:
                    # Fallback 1: providers/models that prefer json_object over strict json_schema
                    payload["response_format"] = {"type": "json_object"}
                    resp = await self._post_with_retry(client, payload, headers)
                if resp.status_code == 400 and "response_format" in payload:
                    # Fallback 2: free-tier routers/models that reject response_format altogether;
                    # structured.complete_json() still parses and validates the JSON payload.
                    payload.pop("response_format", None)
                    resp = await self._post_with_retry(client, payload, headers)
                resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMError(
                f"{self.name} request failed ({self.base_url}, model={self.model}): "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        return _extract_content(resp.json())

    async def _post_with_retry(
        self,
        client: httpx.AsyncClient,
        payload: dict[str, Any],
        headers: dict[str, str],
    ) -> httpx.Response:
        url = f"{self.base_url}/chat/completions"
        resp = await client.post(url, json=payload, headers=headers)
        if resp.status_code in {429, 500, 502, 503, 504}:
            retry_after = resp.headers.get("retry-after", "")
            delay = 2.0
            try:
                delay = min(max(float(retry_after), 0.5), 8.0)
            except ValueError:
                pass
            await asyncio.sleep(delay)
            resp = await client.post(url, json=payload, headers=headers)
        return resp


class MockLLM:
    """Deterministic provider for tests and offline UI development.

    Returns canned JSON keyed by the schema title requested by the caller.
    """

    name = "mock"

    def __init__(self, responses: dict[str, dict[str, Any]] | None = None) -> None:
        self.responses = responses or DEFAULT_MOCK_RESPONSES
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self,
        system: str,
        user: str,
        *,
        json_schema: dict[str, Any] | None = None,
        temperature: float = 0.2,
        max_tokens: int | None = None,
    ) -> str:
        title = (json_schema or {}).get("title", "")
        self.calls.append({"title": title, "system": system, "user": user})
        if title in self.responses:
            return json.dumps(self.responses[title])
        return "I can help with that."


DEFAULT_MOCK_RESPONSES: dict[str, dict[str, Any]] = {
    "ExplainOutput": {
        "verdict": "bug",
        "speech": (
            "This function mutates its default argument: the list is created once and shared "
            "between calls. That is why the second call already contains the first result."
        ),
        "concepts": ["mutable default arguments"],
        "severity": "high",
        "focus_lines": [1],
    },
    "FixOutput": {
        "speech": "Use None as the default and create a fresh list inside the function.",
        "fixed_code": (
            "def append_item(value, items=None):\n"
            "    if items is None:\n"
            "        items = []\n"
            "    items.append(value)\n"
            "    return items\n"
        ),
        "rationale": "The default value is evaluated once at definition time.",
        "lines_changed": [1, 2, 3],
    },
    "TestsOutput": {
        "speech": "I will add a test that calls the function twice and checks the results are independent.",
        "test_code": (
            "from main import append_item\n\n"
            "def test_default_is_not_shared():\n"
            "    assert append_item(1) == [1]\n"
            "    assert append_item(2) == [2]\n"
        ),
    },
    "HintOutput": {
        "speech": "Look at line 1: when does Python evaluate a default argument like an empty list?",
        "highlight_lines": [1],
    },
    "ChatOutput": {
        "speech": "Line 1 creates the default list once at function definition time, so every call shares it.",
        "highlight_lines": [1],
        "expression": "neutral",
        "gesture": "point_screen",
    },
    "EditFeedbackOutput": {
        "speech": "Almost there, but line 1 still uses an empty list default instead of None.",
        "highlight_lines": [1],
    },
}


GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GROQ_OPENAI_URL = "https://api.groq.com/openai/v1"
OPENROUTER_OPENAI_URL = "https://openrouter.ai/api/v1"


def _cloud_specs(settings: Settings) -> dict[str, tuple[str, str, str, str]]:
    """Map cloud provider name -> (base_url, api_key, model, env_var_name)."""
    return {
        "openai": (
            settings.openai_base_url,
            settings.openai_api_key.strip(),
            settings.openai_model,
            "OPENAI_API_KEY",
        ),
        "gemini": (
            GEMINI_OPENAI_URL,
            settings.gemini_api_key.strip(),
            settings.gemini_model,
            "GEMINI_API_KEY",
        ),
        "groq": (
            GROQ_OPENAI_URL,
            settings.groq_api_key.strip(),
            settings.groq_model,
            "GROQ_API_KEY",
        ),
        "openrouter": (
            OPENROUTER_OPENAI_URL,
            settings.openrouter_api_key.strip(),
            settings.openrouter_model,
            "OPENROUTER_API_KEY",
        ),
    }


def build_llm(settings: Settings) -> LLMProvider:
    provider = settings.llm_provider
    cloud = _cloud_specs(settings)
    if provider == "auto":
        provider = next((name for name, (_, key, _, _) in cloud.items() if key), "ollama")
    if provider == "ollama":
        return OllamaLLM(settings.ollama_host, settings.ollama_model, settings.llm_timeout_seconds)
    if provider in cloud:
        base_url, api_key, model, env_var = cloud[provider]
        if not api_key:
            raise LLMError(f"LLM_PROVIDER={provider} requires {env_var} in backend/.env")
        return OpenAICompatibleLLM(
            base_url,
            api_key,
            model,
            settings.llm_timeout_seconds,
            name=provider,
        )
    return MockLLM()
