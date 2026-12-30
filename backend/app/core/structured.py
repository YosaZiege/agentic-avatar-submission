"""Structured LLM output: validate with Pydantic, repair once on failure."""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from .llm import LLMProvider

T = TypeVar("T", bound=BaseModel)

REPAIR_PROMPT = (
    "Your previous answer was not valid for the requested JSON schema. "
    "Return ONLY corrected JSON, with no markdown fences or commentary. "
    "Validation error:\n{error}\n\nPrevious answer:\n{previous}"
)


def _schema_hint(schema: dict[str, Any]) -> str:
    props = schema.get("properties", {})
    required = set(schema.get("required", []))
    fields: list[str] = []
    for name, spec in props.items():
        if "enum" in spec:
            kind = "|".join(repr(v) for v in spec["enum"])
        elif spec.get("type") == "array":
            item_type = (spec.get("items") or {}).get("type", "any")
            kind = f"list[{item_type}]"
        else:
            kind = spec.get("type", "any")
        opt = "" if name in required else "?"
        fields.append(f'"{name}"{opt}: {kind}')
    return "Return ONLY one valid JSON object with keys: {" + ", ".join(fields) + "}."


async def complete_json(
    llm: LLMProvider,
    model_cls: type[T],
    system: str,
    user: str,
    *,
    temperature: float = 0.2,
    max_tokens: int | None = None,
) -> T:
    schema = model_cls.model_json_schema()
    system_with_shape = f"{system}\n{_schema_hint(schema)}"
    attempt_user = user
    last_error: str | None = None
    previous = ""
    for _ in range(2):
        raw = await llm.complete(
            system_with_shape,
            attempt_user,
            json_schema=schema,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        previous = raw or ""
        if not previous.strip():
            last_error = "empty response from model"
        else:
            try:
                return model_cls.model_validate_json(_strip_fences(previous))
            except (ValidationError, ValueError) as exc:
                last_error = str(exc)
        attempt_user = (
            user + "\n\n" + REPAIR_PROMPT.format(error=last_error, previous=previous)
        )
    raise ValueError(f"LLM did not return valid {model_cls.__name__}: {last_error}")


def _strip_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines)
    return text
