"""STT endpoint: disabled path, upload path (fake model), validation."""

from fastapi.testclient import TestClient

from app.core.stt import NullTranscriber, Transcription
from app.main import app


class FakeTranscriber:
    available = True

    def transcribe(self, audio: bytes, suffix: str = ".wav") -> Transcription:
        assert audio == b"fake-audio"
        return Transcription(text="hello mentor", language="en", duration=1.5, model="fake")


def _post(client: TestClient, data: bytes = b"fake-audio"):
    return client.post("/api/stt", files={"audio": ("clip.wav", data, "audio/wav")})


def _with_transcriber(client: TestClient, transcriber):
    original = app.state.transcriber
    app.state.transcriber = transcriber
    return original


def test_stt_disabled_returns_503():
    with TestClient(app) as client:
        original = _with_transcriber(client, NullTranscriber("Speech-to-text is disabled"))
        try:
            response = _post(client)
        finally:
            app.state.transcriber = original
    assert response.status_code == 503
    assert "disabled" in response.json()["detail"].lower()


def test_stt_transcribes_upload():
    with TestClient(app) as client:
        original = _with_transcriber(client, FakeTranscriber())
        try:
            response = _post(client)
        finally:
            app.state.transcriber = original
    assert response.status_code == 200
    body = response.json()
    assert body["text"] == "hello mentor"
    assert body["language"] == "en"
    assert body["model"] == "fake"


def test_stt_rejects_empty_audio():
    with TestClient(app) as client:
        original = _with_transcriber(client, FakeTranscriber())
        try:
            response = _post(client, b"")
        finally:
            app.state.transcriber = original
    assert response.status_code == 422
