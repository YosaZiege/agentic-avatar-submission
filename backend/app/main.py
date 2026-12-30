"""FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .agent.classifier import build_classifier
from .api.routes import router as api_router
from .api.ws import router as ws_router
from .config import get_settings
from .core.llm import build_llm
from .core.rag import KnowledgeBase
from .core.stt import build_transcriber
from .core.tts import EdgeTTSSynthesizer
from .tools.sandbox import DockerSandbox

log = logging.getLogger(__name__)


async def _warm_ollama(host: str, model: str) -> None:
    """Ask Ollama to preload weights into VRAM so the first user click is snappy."""
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            await client.post(
                f"{host.rstrip('/')}/api/generate",
                json={"model": model, "keep_alive": "15m"},
            )
    except Exception:  # noqa: BLE001 - best-effort warmup only
        log.debug("ollama warmup skipped (server not reachable yet)")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    app.state.settings = settings
    app.state.llm = build_llm(settings)
    app.state.kb = KnowledgeBase(
        settings.resolved(settings.chroma_dir), settings.rag_collection
    )
    app.state.sandbox = DockerSandbox(settings.sandbox_image, settings.sandbox_timeout_seconds)
    app.state.classifier = build_classifier(
        settings.resolved(settings.classifier_dir), settings.classifier_enabled
    )
    app.state.transcriber = build_transcriber(settings)
    app.state.tts = EdgeTTSSynthesizer(default_voice=settings.tts_voice)
    settings.resolved(settings.trace_dir).mkdir(parents=True, exist_ok=True)
    warmup: asyncio.Task[None] | None = None
    if app.state.llm.name == "ollama":
        warmup = asyncio.create_task(_warm_ollama(settings.ollama_host, settings.ollama_model))
    clf_warmup = asyncio.create_task(
        asyncio.to_thread(app.state.classifier.classify, "def ok():\n    return 1\n", [])
    )
    try:
        yield
    finally:
        if warmup is not None and not warmup.done():
            warmup.cancel()
        if not clf_warmup.done():
            clf_warmup.cancel()


app = FastAPI(
    title="AI Programming Mentor Avatar",
    version="0.1.0",
    description="Agentic mentor backend for Project H (Agentic AI Avatars).",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(ws_router)

# Serve the built frontend when it exists (production-style single process).
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.exists():
    app.mount("/", StaticFiles(directory=str(_dist), html=True), name="frontend")
