"""Application configuration, loaded from environment / .env."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # LLM ("auto" picks the first configured API key: OpenAI -> Gemini -> Groq -> OpenRouter,
    # otherwise falls back to local Ollama)
    llm_provider: Literal["auto", "openai", "gemini", "groq", "openrouter", "ollama", "mock"] = (
        "auto"
    )
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5-coder:7b"
    openai_base_url: str = "https://api.openai.com/v1"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    openrouter_api_key: str = ""
    openrouter_model: str = "openrouter/free"
    llm_timeout_seconds: int = 180

    # Retrieval
    chroma_dir: str = "../var/chroma"
    rag_collection: str = "python_mentor"

    # Classifier (LoRA adapter produced by ml/classifier/train.py)
    classifier_dir: str = "../var/models/codebert-defect"
    classifier_enabled: bool = True

    # Sandbox
    sandbox_image: str = "mentor-sandbox:latest"
    sandbox_timeout_seconds: int = 20

    # Speech
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    stt_enabled: bool = False
    tts_voice: str = "en-US-AvaNeural"

    # Storage
    trace_dir: str = "../var/traces"

    def resolved(self, value: str) -> Path:
        """Resolve a possibly relative path against the backend directory."""
        path = Path(value)
        return path if path.is_absolute() else (BACKEND_DIR / path).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
