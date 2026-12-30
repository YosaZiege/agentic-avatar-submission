"""Pydantic models for every structured LLM output."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExplainOutput(BaseModel):
    verdict: Literal["clean", "bug", "design"] = Field(
        description=(
            "'clean' ONLY when code has no bugs, gotchas, SOLID smells, or diagnostics; "
            "'bug' for runtime crashes, wrong logic, infinite loops, Python gotchas, or LSP violations; "
            "'design' for SOLID smells (SRP/OCP/DIP) or non-Pythonic style where output is unchanged."
        ),
    )
    speech: str = Field(
        description="1-2 plain spoken English sentences (max 24 words). No markdown, no JSON field names."
    )
    concepts: list[str] = Field(default_factory=list, max_length=4)
    severity: Literal["low", "medium", "high"] = "medium"
    focus_lines: list[int] = Field(
        default_factory=list,
        max_length=8,
        description="1-based line numbers in the original file with defects or design issues",
    )

    @property
    def is_clean(self) -> bool:
        return self.verdict == "clean"


class HintOutput(BaseModel):
    speech: str = Field(
        description="1 short guiding question or clue (max 22 words), plain spoken English, no code"
    )
    highlight_lines: list[int] = Field(
        default_factory=list,
        max_length=6,
        description="1-based line numbers to point the student toward",
    )


class FixOutput(BaseModel):
    speech: str = Field(
        description="1 short spoken sentence (max 20 words) describing the concrete change made"
    )
    rationale: str = Field(description="1 short sentence explaining why the fix works")
    fixed_code: str = Field(description="The full corrected file, not a fragment")


class TestsOutput(BaseModel):
    speech: str = Field(description="1 short spoken sentence (max 20 words) stating what is tested")
    test_code: str = Field(description="A complete pytest file with def test_...(): functions")


class ChatOutput(BaseModel):
    speech: str = Field(
        description="1-2 direct spoken English sentences (max 25 words) answering clearly. No markdown."
    )
    highlight_lines: list[int] = Field(
        default_factory=list,
        max_length=8,
        description="1-based line numbers in the student's code that you refer to",
    )
    expression: Literal["neutral", "thinking", "happy", "confused", "concerned"] = "neutral"
    gesture: Literal["idle", "point_screen", "nod", "shrug"] = "idle"


class EditFeedbackOutput(BaseModel):
    speech: str = Field(
        description="1-2 crisp spoken sentences (max 24 words) explaining why the student's edit still fails"
    )
    highlight_lines: list[int] = Field(
        default_factory=list,
        max_length=6,
        description="1-based line numbers in the student's edited code that still need attention",
    )
