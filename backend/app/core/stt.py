"""Speech-to-text behind a small protocol (roadmap day 23).

`faster-whisper` is optional: when the `stt` extra is not installed or STT is
disabled, `NullTranscriber` keeps the app fully functional for text input.
The Whisper model is loaded lazily on the first transcription.
"""

from __future__ import annotations

import io
import logging
from typing import Protocol

from pydantic import BaseModel

log = logging.getLogger(__name__)


class Transcription(BaseModel):
    text: str
    language: str | None = None
    duration: float | None = None
    model: str | None = None


class Transcriber(Protocol):
    available: bool

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> Transcription: ...


class NullTranscriber:
    """Voice input disabled: raises a readable reason on use."""

    available = False

    def __init__(self, reason: str) -> None:
        self.reason = reason

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> Transcription:
        raise RuntimeError(self.reason)


class WhisperTranscriber:
    """faster-whisper (CTranslate2) transcription, loaded on first use."""

    available = True

    def __init__(
        self, model_name: str, device: str = "cpu", compute_type: str = "int8"
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self._model = None
        self._load_error: str | None = None

    def _load(self) -> None:
        if self._model is not None or self._load_error is not None:
            return
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            self._load_error = f"STT dependencies not installed: {exc}"
            log.warning(self._load_error)
            return
        try:
            self._model = WhisperModel(
                self.model_name, device=self.device, compute_type=self.compute_type
            )
        except Exception as exc:  # noqa: BLE001 - model loading can fail in many ways
            self._load_error = f"Failed to load Whisper model: {type(exc).__name__}: {exc}"
            log.warning(self._load_error)

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> Transcription:
        self._load()
        if self._model is None:
            raise RuntimeError(self._load_error or "Whisper model unavailable")
        segments, info = self._model.transcribe(
            io.BytesIO(audio), vad_filter=True, beam_size=5
        )
        text = " ".join(segment.text.strip() for segment in segments).strip()
        return Transcription(
            text=text,
            language=info.language,
            duration=info.duration,
            model=self.model_name,
        )


def build_transcriber(settings) -> Transcriber:
    """Pick the transcriber from settings (STT is opt-in)."""
    if not settings.stt_enabled:
        return NullTranscriber("Speech-to-text is disabled (set STT_ENABLED=true)")
    return WhisperTranscriber(
        settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
    )
