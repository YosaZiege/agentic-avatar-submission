"""REST endpoints. The WebSocket endpoint in ws.py is the main interactive path."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from ..agent.graph import MentorGraph
from ..core.stt import Transcription
from ..core.tts import VOICES
from ..schemas.events import AgentEvent
from .deps import make_context, sandbox_of, settings_of, transcriber_of, tts_of

router = APIRouter(prefix="/api", tags=["mentor"])

MAX_AUDIO_BYTES = 25 * 1024 * 1024


class AnalyzeRequest(BaseModel):
    code: str = Field(min_length=1)
    filename: str = "main.py"


class SessionResponse(BaseModel):
    session_id: str


class AnalyzeResponse(BaseModel):
    events: list[AgentEvent]


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1500)
    voice: str | None = None
    rate: str = "+4%"


@router.get("/health")
async def health(request: Request) -> dict[str, object]:
    settings = settings_of(request)
    sandbox = sandbox_of(request)
    tts = tts_of(request)
    llm = request.app.state.llm
    return {
        "status": "ok",
        "llm_provider": llm.name,
        "llm_model": getattr(llm, "model", llm.name),
        "sandbox_image": settings.sandbox_image,
        "sandbox_ready": sandbox.image_exists(),
        "stt_enabled": settings.stt_enabled,
        "tts_available": tts.available,
        "tts_default_voice": tts.default_voice,
        "tts_voices": VOICES,
    }


@router.post("/tts")
async def text_to_speech(request: Request, body: TTSRequest) -> Response:
    """Synthesize mentor speech into MP3 audio using neural voices."""
    tts = tts_of(request)
    if not tts.available:
        raise HTTPException(status_code=503, detail="Neural TTS is unavailable")
    try:
        audio = await tts.synthesize(body.text, voice=body.voice, rate=body.rate)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return Response(content=audio, media_type="audio/mpeg")


@router.post("/stt", response_model=Transcription)
async def speech_to_text(
    request: Request, audio: Annotated[UploadFile, File()]
) -> Transcription:
    """Push-to-talk transcription: multipart audio upload -> text."""
    transcriber = transcriber_of(request)
    if not transcriber.available:
        reason = getattr(transcriber, "reason", "Speech-to-text is unavailable")
        raise HTTPException(status_code=503, detail=reason)
    data = await audio.read()
    if not data:
        raise HTTPException(status_code=422, detail="empty audio upload")
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="audio too large (max 25 MB)")
    suffix = Path(audio.filename or "audio.wav").suffix or ".wav"
    try:
        return await run_in_threadpool(transcriber.transcribe, data, suffix)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/session", response_model=SessionResponse)
async def create_session() -> SessionResponse:
    return SessionResponse(session_id=uuid4().hex[:16])


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(request: Request, body: AnalyzeRequest) -> AnalyzeResponse:
    """Non-streaming variant of the graph, useful for tests and curl."""
    ctx = make_context(request, f"rest-{uuid4().hex[:12]}")
    graph = MentorGraph(ctx)
    events = [event async for event in graph.stream(body.code, body.filename)]
    return AnalyzeResponse(events=events)
