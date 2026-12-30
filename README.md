# AI Programming Mentor Avatar (Project H)

An interactive 3D VRM programming mentor for Python (GLSID 3, ENSET Mohammedia).
- Accepts Python code (paste or `.py` file upload) and voice/text questions.
- Detects bugs and SOLID/PEP 8 issues using Ruff, custom AST analyzers, and a fine-tuned **UniXcoder + LoRA** defect classifier.
- Grounds explanations and follow-up Q&A in a ChromaDB RAG knowledge base (Python, pytest, PEP 8, SOLID).
- Guides you step by step (hints, partial-fix coaching, single-issue fixes) and **proves** fixes by running generated `pytest` suites inside an isolated Docker sandbox.
- Drives a 3D VRM avatar with neural TTS, real-time lip-sync, expressions, eye tracking, and pointing gestures.

---

## How to Run

### Prerequisites
- [uv](https://docs.astral.sh/uv/) (Python 3.11+ manager)
- [Node.js 20+](https://nodejs.org/)
- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (running)
- **One API key** (free from [Google AI Studio](https://aistudio.google.com/apikey), [Groq](https://console.groq.com/keys), or [OpenRouter](https://openrouter.ai/keys), or an OpenAI key) **or** [Ollama](https://ollama.com/) with a local GPU

### 1. Configure `backend/.env`
Copy `backend/.env.example` to `backend/.env`.

**Option A — Cloud API key (easiest, works on any laptop):**
With `LLM_PROVIDER=auto`, paste **any single key** into `backend/.env` (no OpenAI key? See **[Free API Keys](#free-api-keys-no-credit-card-needed)** at the bottom for free Google, Groq, and OpenRouter setup):
```env
LLM_PROVIDER=auto
OPENAI_API_KEY=sk-...
```
*(Or paste `GEMINI_API_KEY=...`, `GROQ_API_KEY=...`, or `OPENROUTER_API_KEY=...` instead — the backend detects it automatically.)*

**Option B — Local GPU with Ollama (free, offline):**
Leave all API keys empty in `backend/.env`, pull a model that fits your VRAM, and set `OLLAMA_MODEL`:

| GPU VRAM | Recommended Ollama Model | Command |
|---|---|---|
| **4 GB** (e.g. RTX 3050 Laptop) | `qwen2.5-coder:3b` (~1.9 GB) | `ollama pull qwen2.5-coder:3b` |
| **6 GB** (e.g. RTX 2060 / 3060 Laptop) | `qwen2.5-coder:7b` (~4.7 GB) or `3b` | `ollama pull qwen2.5-coder:7b` |
| **8 GB** (e.g. RTX 3070 / 4060) | `qwen2.5-coder:7b` (~4.7 GB) | `ollama pull qwen2.5-coder:7b` |
| **12 GB+** (e.g. RTX 3060 12G / 4070 Super) | `qwen2.5-coder:7b` (fastest) or `14b` (~9 GB) | `ollama pull qwen2.5-coder:7b` |

*(No key and no GPU? Set `LLM_PROVIDER=mock` for a deterministic offline demo.)*

### 2. Install dependencies & build the Docker sandbox
From the repository root:
```bash
# Backend environment (FastAPI, Ruff, Chroma RAG, PyTorch/PEFT, edge-tts)
cd backend
uv sync --extra dev --extra rag --extra ml

# Populate the RAG knowledge base (~5 seconds)
cd ..
uv run --project backend python scripts/ingest_corpus.py --docs corpus --reset

# Build the isolated Docker pytest sandbox
docker build -t mentor-sandbox:latest sandbox

# Frontend packages
cd frontend
npm install
```

### 3. Launch the app (two terminals)
```bash
# Terminal 1 — Backend (http://localhost:8000)
cd backend
uv run uvicorn app.main:app --reload --port 8000

# Terminal 2 — Frontend (http://localhost:5173)
cd frontend
npm run dev
```
Open **http://localhost:5173** in Chrome or Edge.

---

## Architecture

The system follows the 5-layer agentic avatar architecture:

1. **Perception & Specialized Deep Learning:** Code editor (paste or `.py` upload), voice input (Web Speech API or optional Faster-Whisper STT), Ruff + custom AST/SOLID static analyzers, and a fine-tuned **UniXcoder + LoRA** 5-class defect classifier (`clean`, `boundary`, `operator`, `logic`, `design_smell`) running in ~28 ms on CPU.
2. **Generative Intelligence & RAG:** OpenAI / Ollama LLM behind a strict Pydantic JSON layer (`structured.py`), conversational memory, and a ChromaDB vector store built from [`corpus/`](corpus/) returning grounded documentation excerpts and citations on both analysis and live Q&A.
3. **Agentic Control & Sandbox Proof:** Explicit deterministic graph (`parse -> analyze -> classify -> retrieve -> explain -> fix -> testgen -> sandbox(before) -> sandbox(after) -> verify`) with Guided one-issue-at-a-time mentoring and Auto mode. Untrusted code executes inside a hardened Docker container (`--network none`, `--read-only`, non-root, memory/PID/timeout limits). Every claim carries a trace `run_id` so the mentor never reports a test pass without sandbox proof.
4. **Behavior Generation:** Streams structured `AgentEvent` messages over WebSocket (`/ws/{session_id}`) carrying speech, line highlights, expressions (`neutral`, `thinking`, `happy`, `confused`, `concerned`), gestures (`point_screen`, `nod`, `shrug`), and panel data.
5. **Interactive 3D Avatar:** React + Monaco + `three-vrm` viewport with `edge-tts` neural voices (`POST /api/tts`), Web Audio `AnalyserNode` viseme lip-sync, eye/head tracking toward highlighted code lines, and categorized walkthrough cards.

---

## Pre-Trained Model & RAG Artifacts (Included — No Retraining Needed)

The trained adapter and source corpus are both included in the repository:
- **Classifier (`var/models/codebert-defect/`):** Fine-tuned `microsoft/unixcoder-base` + LoRA adapter (~17 MB, **already committed in this repo**). Runs on **any PC CPU in ~28 ms** with no GPU required (`0.87` macro-F1, `87%` accuracy on held-out unseen modules vs. `0.33` macro-F1 for zero-shot `qwen2.5-coder:7b`). On the very first startup, `transformers` downloads the base `microsoft/unixcoder-base` weights (~500 MB) once into the local Hugging Face cache. Full experiments are in `ml/classifier/RESULTS.md`.
- **RAG corpus (`corpus/`):** Build the local index with the `ingest_corpus.py` command in Step 2. The corpus scored 8/8 top-1 hits on `scripts/eval_rag.py`.
- **No separate archive or retraining is needed.** A hosted LLM or the mock provider can be used without a GPU.

---

## Documentation & Deliverables

- [Architecture and API reference](ARCHITECTURE.md)
- Technical report and presentation are separate submission files.
- Detailed developer & AI handoff context: `context.md`
- Classifier benchmark history: `ml/classifier/RESULTS.md`
- Team: **Youssef NAZIH**, **Youssef RAHIOUI**, **Youness HATTABI**, **Hicham BEN HSINE** (GLSID 3, ENSET Mohammedia — Supervisor: **Pre. OUHMIDA**)

---

## Free API Keys (No Credit Card Needed)

Don't have an OpenAI key or a dedicated GPU? Pick **any one** of the three free providers below, create a key in 1 minute, paste it into `backend/.env`, and restart the backend. No extra URLs or code changes are needed.

### 1. Google AI Studio — Gemini *(Recommended)*
1. Open **[Google AI Studio API Keys](https://aistudio.google.com/apikey)** and sign in with a Google account.
2. Click **Create API key** and copy the key (starts with `AIza...`).
3. Put this in `backend/.env`:
```env
LLM_PROVIDER=auto
GEMINI_API_KEY=AIza...
```
- Uses `gemini-2.5-flash` by default (~10 req/min, ~250–500 req/day free).

### 2. Groq *(Fastest Free Option)*
1. Open **[Groq Console Keys](https://console.groq.com/keys)** and create a free account.
2. Click **Create API Key** and copy the key (starts with `gsk_...`).
3. Put this in `backend/.env`:
```env
LLM_PROVIDER=auto
GROQ_API_KEY=gsk_...
```
- Uses `openai/gpt-oss-20b` by default (~30 req/min, ~1,000 req/day free).

### 3. OpenRouter *(Automatic Free Model Router)*
1. Open **[OpenRouter Keys](https://openrouter.ai/keys)** and sign in.
2. Click **Create Key** and copy the key (starts with `sk-or-...`).
3. Put this in `backend/.env`:
```env
LLM_PROVIDER=auto
OPENROUTER_API_KEY=sk-or-...
```
- Uses `openrouter/free` by default, which automatically picks an available free model.

### Notes
- **Priority when `LLM_PROVIDER=auto`:** `OPENAI_API_KEY` -> `GEMINI_API_KEY` -> `GROQ_API_KEY` -> `OPENROUTER_API_KEY` -> local Ollama. If you store more than one key in `backend/.env`, force a specific one with `LLM_PROVIDER=gemini`, `LLM_PROVIDER=groq`, `LLM_PROVIDER=openrouter`, `LLM_PROVIDER=openai`, or `LLM_PROVIDER=ollama`.
- **DeepSeek / other OpenAI-compatible APIs (paid/prepaid):** DeepSeek's official API does not have a permanent free tier, but if you have a key you can use it with:
```env
LLM_PROVIDER=openai
OPENAI_BASE_URL=https://api.deepseek.com/v1
OPENAI_API_KEY=sk-...
OPENAI_MODEL=deepseek-chat
```
