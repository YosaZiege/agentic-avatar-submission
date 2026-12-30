"""Neural text-to-speech using Microsoft Edge neural voices (edge-tts).

Streams natural female voices (Ava, Aria, Jenny, Sonia, Emma) as MP3 audio
so the frontend can drive real Web Audio AnalyserNode lip-sync on the VRM
avatar. Falls back cleanly if edge-tts is missing or offline.
"""

from __future__ import annotations

import logging
import re
from collections import OrderedDict

log = logging.getLogger(__name__)

DEFAULT_VOICE = "en-US-AvaNeural"

VOICES: list[dict[str, str]] = [
    {"id": "en-US-AvaNeural", "label": "Ava (US, Warm)"},
    {"id": "en-US-AriaNeural", "label": "Aria (US, Clear)"},
    {"id": "en-US-JennyNeural", "label": "Jenny (US, Conversational)"},
    {"id": "en-US-EmmaNeural", "label": "Emma (US, Crisp)"},
    {"id": "en-GB-SoniaNeural", "label": "Sonia (UK, Calm)"},
]

ALLOWED_VOICES = {v["id"] for v in VOICES}

_MD_FENCE = re.compile(r"```[\s\S]*?```")
_MD_INLINE = re.compile(r"`([^`]+)`")
_MD_BOLD = re.compile(r"\*\*([^*]+)\*\*")
_MD_ITALIC = re.compile(r"\*([^*]+)\*")
_WS = re.compile(r"\s+")


def clean_speech_text(text: str) -> str:
    cleaned = _MD_FENCE.sub(" ", text)
    cleaned = _MD_INLINE.sub(r"\1", cleaned)
    cleaned = _MD_BOLD.sub(r"\1", cleaned)
    cleaned = _MD_ITALIC.sub(r"\1", cleaned)
    return _WS.sub(" ", cleaned).strip()


class EdgeTTSSynthesizer:
    """Async edge-tts synthesizer with a small in-memory LRU cache."""

    def __init__(self, default_voice: str = DEFAULT_VOICE, cache_size: int = 64) -> None:
        self.default_voice = default_voice if default_voice in ALLOWED_VOICES else DEFAULT_VOICE
        self._cache_size = cache_size
        self._cache: OrderedDict[tuple[str, str, str], bytes] = OrderedDict()

    @property
    def available(self) -> bool:
        try:
            import edge_tts  # noqa: F401
        except ImportError:
            return False
        return True

    async def synthesize(
        self, text: str, *, voice: str | None = None, rate: str = "+4%"
    ) -> bytes:
        cleaned = clean_speech_text(text)
        if not cleaned:
            raise ValueError("empty text")
        chosen = voice if voice in ALLOWED_VOICES else self.default_voice
        key = (chosen, rate, cleaned)
        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached

        try:
            import edge_tts
        except ImportError as exc:
            raise RuntimeError("edge-tts is not installed") from exc

        chunks: list[bytes] = []
        try:
            communicate = edge_tts.Communicate(cleaned, chosen, rate=rate)
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    data = chunk.get("data")
                    if data:
                        chunks.append(data)
        except Exception as exc:
            log.warning("edge-tts synthesis failed: %s: %s", type(exc).__name__, exc)
            raise RuntimeError(f"TTS synthesis failed: {exc}") from exc

        audio = b"".join(chunks)
        if not audio:
            raise RuntimeError("TTS returned empty audio")

        self._cache[key] = audio
        self._cache.move_to_end(key)
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return audio
