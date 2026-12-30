# Agent Instructions (`agentic-avatar`)

Read `context.md` for full architecture, invariants, and verification commands, and `README.md` for quickstart instructions.

## Helping a Teammate Run This Project (Fastest Path)

1. **Pre-trained classifier is already included:** `var/models/codebert-defect/` (~17 MB, UniXcoder + LoRA) is committed in git and runs on **any PC CPU** (~28 ms, no GPU or retraining needed). First run caches `microsoft/unixcoder-base` (~500 MB) once.
2. **LLM key (`backend/.env`):** Copy `backend/.env.example` to `backend/.env`. Keep `LLM_PROVIDER=auto` and paste **any one** key — free keys with no credit card work via `GEMINI_API_KEY` (Google AI Studio), `GROQ_API_KEY` (Groq), or `OPENROUTER_API_KEY` (OpenRouter), or paid `OPENAI_API_KEY`, or leave all keys empty to use local Ollama (`qwen2.5-coder:3b` for 4 GB VRAM, `7b` for 6–12 GB+ VRAM).
3. **One-time setup (requires `uv`, Node.js 20+, and Docker Desktop running):**
   - `cd backend && uv sync --extra dev --extra rag --extra ml`
   - `uv run --project backend python scripts/ingest_corpus.py --docs corpus --reset` (builds `var/chroma/`)
   - `docker build -t mentor-sandbox:latest sandbox`
   - `cd frontend && npm install`
4. **Launch (two terminals):**
   - Backend: `cd backend && uv run uvicorn app.main:app --reload --port 8000`
   - Frontend: `cd frontend && npm run dev` -> open `http://localhost:5173`
