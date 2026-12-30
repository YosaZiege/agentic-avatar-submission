"""Composition root: builds the per-session graph context from settings."""

from __future__ import annotations

from pathlib import Path

from fastapi import Request

from ..agent.state import RunContext
from ..config import Settings
from ..core.llm import LLMProvider
from ..core.rag import KnowledgeBase
from ..core.stt import Transcriber
from ..core.tracing import Tracer
from ..core.tts import EdgeTTSSynthesizer
from ..tools.sandbox import DockerSandbox


def settings_of(request: Request) -> Settings:
    return request.app.state.settings


def llm_of(request: Request) -> LLMProvider:
    return request.app.state.llm


def kb_of(request: Request) -> KnowledgeBase:
    return request.app.state.kb


def sandbox_of(request: Request) -> DockerSandbox:
    return request.app.state.sandbox


def transcriber_of(request: Request) -> Transcriber:
    return request.app.state.transcriber


def tts_of(request: Request) -> EdgeTTSSynthesizer:
    return request.app.state.tts


def make_context(request: Request, session_id: str) -> RunContext:
    settings = settings_of(request)
    tracer = Tracer(session_id, Path(settings.resolved(settings.trace_dir)))
    return RunContext(
        llm=llm_of(request),
        kb=kb_of(request),
        sandbox=sandbox_of(request),
        tracer=tracer,
        classifier=request.app.state.classifier,
    )
