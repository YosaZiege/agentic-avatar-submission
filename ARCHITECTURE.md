# Architecture

## Layers

```
User (Python code, text, voice)
  |
  1. Perception        browser STT (or Faster-Whisper), editor/.py file input
                       + UniXcoder/LoRA defect classifier
  |
  2. Generative        LLM provider (Ollama Qwen2.5-Coder / OpenAI-compatible / mock)
                       + prompt layer + RAG (ChromaDB) + session memory
  |
  3. Agentic           deterministic graph: parse -> analyze -> classify -> retrieve
                       -> explain -> fix -> testgen -> sandbox(before)
                       -> sandbox(after) -> verify
  |
  4. Behavior          event fields: expression, gesture, highlight, speech
  |
  5. Avatar            three-vrm VRM + TTS + lip-sync + Monaco + panels
```

The LLM is used only for language tasks. It never chooses control flow and never
decides whether a test passed.

## Event contract

`backend/app/schemas/events.py` (mirrored in `frontend/src/types.ts`) defines
`AgentEvent`:

| field | meaning |
|---|---|
| `kind` | status, speech, highlight, expression, gesture, panel, citations, provenance, error |
| `speech` | text to display and speak |
| `highlight` | file + line numbers + severity for the code editor |
| `expression` / `gesture` | avatar behavior |
| `panel` | structured UI payload (diagnostics, diff, test_report, classifier) |
| `citations` | RAG sources |
| `provenance` | claim id -> tool + run id (evidence) |

Every event is appended to `var/traces/<session>.jsonl`.

## Provenance

Tool runs are recorded by `Tracer.tool_run(tool, inputs, outputs)`, which returns
a `run_id`. The UI shows provenance under each mentor message, and the
verification node only speaks about tests using sandbox run ids from the trace.
The demo rule "never claim a test ran without proof" is therefore structural,
not a prompt instruction.

## Sandbox hardening

`app/tools/sandbox.py` runs `pytest` inside Docker with:

- `--network none`
- non-root `--user UID:GID`
- read-only root filesystem, `--tmpfs /tmp`
- `--memory 256m`, `--cpus 0.5`, `--pids-limit 128`
- workspace mounted read-only, only the report directory writable
- wall-clock timeout

Results are parsed from `pytest-json-report`, never from stdout heuristics.

## RAG

Corpus: Python language reference/tutorial, stdlib pages for common modules,
pytest docs, PEP 8. Chunked with headings as section metadata, embedded with
`all-MiniLM-L6-v2`, stored in ChromaDB. Citations carry chunk ids so the UI can
show exact sources.

## REST / WebSocket API

| method | path | purpose |
|---|---|---|
| GET | `/api/health` | status, LLM provider, sandbox image readiness, STT flag |
| POST | `/api/session` | create a session id |
| POST | `/api/analyze` | non-streaming graph run (tests, curl) |
| POST | `/api/tts` | synthesize mentor speech |
| POST | `/api/stt` | push-to-talk transcription (multipart audio -> text) |
| WS | `/ws/{session_id}` | interactive streaming |

WebSocket client messages:

```json
{"type": "analyze", "code": "...", "filename": "main.py"}
{"type": "ping"}
```

Server messages are serialized `AgentEvent`s, ending with
`{"kind": "status", "status": "done"}`.

## ML integration point

`backend/app/agent/classifier.py` defines the `Classifier` protocol. The
submission includes a UniXcoder + LoRA adapter in `var/models/codebert-defect/`;
`CodeBERTClassifier` reads the base model from the adapter configuration and
falls back to `HeuristicClassifier` if the model cannot be loaded.
