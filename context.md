# Project Context & Handoff Guide (`agentic-avatar`)

> Read this file first when starting a new AI session or onboarding a teammate. It documents how the project works, how to run it on different GPUs or cloud models, what each version (`v1`–`v6`) changed, and the engineering invariants that must not be broken.
>
> **Single source of truth for requirements:** Always follow `Agentic_AI_Avatars_Cahiers_des_charges.pdf` (Project H: AI Programming Mentor Avatar).

---

## 1. Project Overview

**Course project:** Agentic AI Avatars — **Project H: AI Programming Mentor Avatar** (Python-only).  
**Goal:** An interactive 3D VRM programming mentor that reviews Python code, isolates each bug or SOLID/style issue, guides the student step-by-step (hints, partial-fix feedback, Q&A with line highlights, voice I/O), proposes minimal fixes, and **proves** fixes by running generated pytest suites inside an isolated Docker sandbox.

**Core rule:** The mentor never claims a test ran or passed unless the Docker sandbox report says so. Every UI card carries tool provenance (`tool` + `run_id`) backed by JSONL trace logs in `var/traces/`.

**Course deliverables:**
- Executable app with live 3D avatar demo
- Submission repository (snapshot of the team repository, `Youness1194/agentic-avatar`, at `987a693`)
- [Architecture and API documentation](ARCHITECTURE.md)
- Technical report (15–20 pages), 4-minute slide deck (max 10 slides), 4-minute demo video

---

## 2. Quickstart — How to Run (Windows 11 / macOS / Linux)

### Prerequisites
1. **uv** (manages Python 3.11+ and `.venv` automatically):
   - Windows PowerShell: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - macOS/Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`
2. **Node.js 20+** and **npm** (for the React + Vite frontend).
3. **Docker Desktop** (must be running to execute pytest inside `mentor-sandbox:latest`).
4. **An LLM backend** — either local **Ollama** (free, offline) or a hosted OpenAI-compatible API key (see Section 3).

### Step 1: Configure `backend/.env` (gitignored — never commit)
Copy `backend/.env.example` to `backend/.env`.
- **Easiest (any PC/laptop, free, no credit card):** Keep `LLM_PROVIDER=auto` and paste **any one** free API key (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`), or a paid `OPENAI_API_KEY` — see Section 3C and the bottom of `README.md`.
- **Local GPU (Ollama, free & offline):** Leave all API keys empty and configure Ollama:

```env
LLM_PROVIDER=auto
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=qwen2.5-coder:7b
LLM_TIMEOUT_SECONDS=180

SANDBOX_IMAGE=mentor-sandbox:latest
SANDBOX_TIMEOUT_SECONDS=20

CHROMA_DIR=../var/chroma
RAG_COLLECTION=python_mentor
CLASSIFIER_DIR=../var/models/codebert-defect
CLASSIFIER_ENABLED=true
TRACE_DIR=../var/traces

STT_ENABLED=false
TTS_VOICE=en-US-AvaNeural
```

### Step 2: Pull an Ollama model (if running locally)
```powershell
ollama pull qwen2.5-coder:7b
```
*(On a 4 GB VRAM laptop like an RTX 3050, use `qwen2.5-coder:3b` or a cloud model — see Section 3.)*

### Step 3: Install dependencies, populate RAG, & build the Docker sandbox
Run from the repository root:

```powershell
# Backend Python environment (includes dev + ruff + edge-tts + RAG + ML classifier)
cd backend
uv sync --extra dev --extra rag --extra ml

# Populate the RAG vector store (Python + pytest + PEP 8 + SOLID docs, ~5 seconds)
cd ..
backend\.venv\Scripts\python.exe scripts\ingest_corpus.py --docs corpus --reset

# Build the isolated Docker pytest sandbox image
docker build -t mentor-sandbox:latest sandbox

# Frontend packages
cd frontend
npm install
```

*(The trained **UniXcoder + LoRA** defect classifier weights in `var/models/codebert-defect/` are already committed in git — no extra download, unzip, or retraining needed. On first startup, `transformers` caches `microsoft/unixcoder-base` (~500 MB) once and runs on CPU in ~28 ms.)*

### Step 4: Start both servers (two terminals)

**Terminal 1 — Backend (FastAPI + WebSocket on `:8000`):**
```powershell
cd backend
uv run uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — Frontend (Vite on `:5173`, proxies `/api` and `/ws` to `:8000`):**
```powershell
cd frontend
npm run dev
```

Open **http://localhost:5173** in Chrome or Edge.
- Make sure Docker Desktop is awake (even if it says "Resource Saver mode", launching a sandbox test wakes it automatically).
- Make sure Ollama is running (`ollama list` in PowerShell checks it; on Windows it runs in the system tray).

---

## 3. Running on Different Hardware & Non-Local Models

### A. Desktop GPU (8–12 GB+ VRAM, e.g. RTX 4070 Super)
- **Best local setup:** `LLM_PROVIDER=ollama` with `OLLAMA_MODEL=qwen2.5-coder:7b` (~4.7 GB VRAM).
- Fast (~1–2s per node), strong Python/SOLID reasoning, 100% free and offline.
- Backend pre-warms the model into VRAM on startup (`keep_alive: "15m"`).

### B. Laptop GPU (4 GB VRAM, e.g. RTX 3050 Laptop)
You have **three** great options for a class demo:

1. **Best quality — Remote into your 4070 Super PC (or point Ollama over LAN/Tailscale):**
   - **Parsec / RustDesk / Moonlight:** Stream your 4070 Super desktop straight onto the laptop in class. Zero laptop VRAM needed.
   - **Or Tailscale + remote Ollama:** On the 4070 Super PC, set Windows env var `OLLAMA_HOST=0.0.0.0:11434` and restart Ollama. On the 3050 laptop's `backend/.env`, set:
     ```env
     LLM_PROVIDER=ollama
     OLLAMA_HOST=http://<4070-pc-tailscale-ip>:11434
     OLLAMA_MODEL=qwen2.5-coder:7b
     ```
     The frontend, backend, and Docker run locally on the laptop while only LLM calls go to the 4070 Super.
2. **100% local offline backup on the RTX 3050 (4 GB VRAM):**
   - `qwen2.5-coder:7b` (~4.7 GB) will spill onto system RAM and slow down heavily on 4 GB VRAM.
   - Use **`qwen2.5-coder:3b`** (~1.9 GB) instead:
     ```powershell
     ollama pull qwen2.5-coder:3b
     ```
     And in `backend/.env`:
     ```env
     LLM_PROVIDER=ollama
     OLLAMA_MODEL=qwen2.5-coder:3b
     ```
   - All deterministic AST/SOLID detectors (`AST001`–`AST005`, `SOLID-*`), per-issue splicing, and testgen guardrails (`_ensure_pytest_functions`, `_ensure_main_imports`, diagnostic test hints) are specifically designed to keep smaller 3B models reliable.
3. **Cloud / Non-Local Model (zero GPU required — works on any laptop):** see below.

### C. Non-Local / Cloud Models (Free & Paid Keys)
With `LLM_PROVIDER=auto` (default), pasting **any one** API key into `backend/.env` automatically selects that provider (priority: `OPENAI_API_KEY` -> `GEMINI_API_KEY` -> `GROQ_API_KEY` -> `OPENROUTER_API_KEY` -> local `ollama`). You can also pin `LLM_PROVIDER=gemini|groq|openrouter|openai` explicitly.

- **Google AI Studio / Gemini (Free, no credit card):**
  ```env
  LLM_PROVIDER=auto
  GEMINI_API_KEY=AIza...
  # Optional override (default: gemini-2.5-flash)
  ```
- **Groq (Free, no credit card, fast):**
  ```env
  LLM_PROVIDER=auto
  GROQ_API_KEY=gsk_...
  # Optional override (default: openai/gpt-oss-20b)
  ```
- **OpenRouter (Free, no credit card, auto-routes `:free` models):**
  ```env
  LLM_PROVIDER=auto
  OPENROUTER_API_KEY=sk-or-...
  # Optional override (default: openrouter/free)
  ```
- **OpenAI or any custom OpenAI-compatible API (e.g. DeepSeek `https://api.deepseek.com/v1`):**
  ```env
  LLM_PROVIDER=auto
  OPENAI_BASE_URL=https://api.openai.com/v1
  OPENAI_API_KEY=sk-...
  OPENAI_MODEL=gpt-4o-mini
  ```

*(Note: `OpenAICompatibleLLM` automatically falls back on HTTP 400 from `json_schema` -> `json_object` -> plain text while `structured.complete_json()` enforces Pydantic validation, and retries once with a short backoff on HTTP 429/5xx.)*

### D. Deterministic Offline Demo (no LLM, no API key)
```env
LLM_PROVIDER=mock
```
Returns canned JSON outputs for `SAMPLE_BUGGY` so you can test the UI, VRM avatar, and Docker pipeline with zero model overhead.

### E. Optional Voice Add-ons
- **TTS (mentor voice):** Works out of the box via Microsoft neural voices (`edge-tts`, `POST /api/tts`, default `en-US-AvaNeural`), with real-time Web Audio `AnalyserNode` lip-sync and automatic browser `speechSynthesis` fallback if offline.
- **STT (push-to-talk mic):** Works in Chrome/Edge via browser Web Speech API with zero extra setup. For local Faster-Whisper backend STT:
  ```powershell
  cd backend
  uv sync --extra stt --extra dev
  ```
  Set `STT_ENABLED=true` in `backend/.env` (`WHISPER_MODEL=small`, `WHISPER_DEVICE=cpu`, `WHISPER_COMPUTE_TYPE=int8`, or `cuda`/`float16` on GPU).

---

## 4. Pre-Trained Classifier & Local Runtime Data (`var/`)

- `var/models/codebert-defect/` (**tracked in git**, ~17 MB) — pre-trained **UniXcoder + LoRA** 5-class defect classifier (`12.4 MB` adapter, `0.87` macro-F1 / `87%` accuracy on held-out unseen modules, ~28 ms inference on CPU). Included directly in the repo so `git clone` works out of the box on any teammate's PC with **zero retraining, zero GPU requirement, and zero manual downloads**. Only the first startup downloads the base `microsoft/unixcoder-base` (~500 MB) into `~/.cache/huggingface` once; after that it runs offline on CPU.
- `var/chroma/` (**gitignored**) — ChromaDB RAG index (`37` chunks across Python FAQ, Classes, Built-in Types, Expressions, Asyncio, pytest, PEP 8, and SOLID principles; `8/8` top-1 hit rate on `scripts/eval_rag.py`). Built locally from the committed `corpus/` folder with:
  ```powershell
  uv run --project backend python scripts/ingest_corpus.py --docs corpus --reset
  ```
- `var/traces/` (**gitignored**) — ephemeral per-session JSONL trace logs (safe to delete anytime).

---

## 5. Architecture & Key Files Map

### Agent Graph (`backend/app/agent/`)
```
DIAGNOSE_NODES: parse -> analyze -> classify -> retrieve -> explain
FIX_NODES:      fix
VERIFY_NODES:   testgen -> run_before -> run_after -> verify
```
- **Auto mode:** runs `DIAGNOSE_NODES + FIX_NODES + VERIFY_NODES` end-to-end.
- **Guided mode (default):** pauses after `explain` (`awaiting:fix`), lets the user focus individual issues, ask for hints, edit `main.py` and click **Check my edit**, request a single-issue **Fix `<symbol>`**, or click **Fix & prove all**.

### Important Files
| File | Responsibility |
|---|---|
| `backend/app/api/ws.py` | WebSocket `/ws/{session_id}`: `analyze`, `step` (`focus_issue`, `hint`, `fix`, `verify`, `finish`, `check_user_fix`), `chat` Q&A |
| `backend/app/agent/issues.py` | `DetectedIssue`, `top_level_spans`, `build_issues`, `changed_symbols`, `diagnostics_for_symbol`, `splice_single_symbol` (preserves new helpers), `refresh_issue_lines` |
| `backend/app/tools/static_analysis.py` | `ruff` (`E,F,B`) + deterministic AST bug & SOLID detectors (`AST001`–`AST005`, `SOLID-LSP/SRP/OCP/DIP`) |
| `backend/app/agent/classifier.py` | `HeuristicClassifier` + dynamic `CodeBERTClassifier` (reads `base_model_name_or_path` from `adapter_config.json`, supports CodeBERT & UniXcoder LoRA) |
| `backend/app/core/rag.py` | `KnowledgeBase` (ChromaDB + ONNX MiniLM) returning `Citation` with doc, section, chunk_id, score, and real `excerpt` text |
| `corpus/` | Self-contained 8-file Markdown RAG corpus (Python FAQ, Classes, Built-in Types, Expressions, Asyncio, pytest, PEP 8, SOLID) |
| `ml/classifier/` | Function-level balanced AST mutator (`mutate.py`), LoRA trainer (`train.py`), evaluator (`evaluate.py`), LLM zero-shot baseline (`eval_zero_shot.py`), and full benchmark report (`RESULTS.md`) |
| `backend/app/agent/prompts.py` | All system & user prompts (`explain`, `hint`, `fix`, `testgen`, `testgen_refine`, `edit_feedback`, `chat`) + diagnostic test hints |
| `backend/app/agent/nodes/fix.py` | `_clean_code` (strips fences, line numbers, double-escaped `\n`), scoped single-symbol fix |
| `backend/app/agent/nodes/testgen.py` | `_ensure_pytest_functions`, `_ensure_main_imports` (patches partial missing imports), `_drop_original_tests`, `untrusted_attempt` mode |
| `backend/app/agent/nodes/verify.py` | Bounded 1-retry `_refine_tests_once`, `inverted_tests`, `is_design_change`, `_mark_verified_issues` |
| `backend/app/tools/sandbox.py` | Isolated Docker runner (`--network none`, `--read-only`, `--pids-limit 64`, 256m RAM, timeout exit-124 handling, collector-error detection) |
| `backend/app/core/llm.py` | `OllamaLLM` (`format: "json"`, `repeat_penalty: 1.15`, 5xx retry), `OpenAICompatibleLLM`, `MockLLM` |
| `backend/app/core/structured.py` | `complete_json()` — appends schema hint, extracts/validates JSON with Pydantic, 1 repair retry |
| `backend/app/core/tts.py` | `EdgeTTSSynthesizer` (`POST /api/tts`) with voice allowlist & MP3 caching |
| `frontend/src/App.tsx` | Studio layout, WebSocket event reducer, `synced_code` editor sync, Guided/Auto toggle, beat stepper |
| `frontend/src/components/AvatarView.tsx` | Three.js + `@pixiv/three-vrm` viewport, `Box3` framing, `lookAt` eye/head tracking toward active code line, real audio lip-sync |
| `frontend/src/components/ChatPanel.tsx` | Clickable `Issues (X/Y resolved)` checklist, categorized cards (distinct shapes/colors), Guided action bar, chat + push-to-talk |
| `frontend/src/components/CodeEditor.tsx` | Monaco editor + Diff tab + Tests tab + line highlighting + selection Ask/Hint |
| `frontend/src/lib/tts.ts` | Queued neural MP3 playback + Web Audio `AnalyserNode` mouth amplitude + browser `speechSynthesis` fallback |

---

## 6. Version History (`v1` → `v6`)

Baseline commit `44dd46a` (`fixed issue`) is the teammate's original work (**never rewrite or squash commits at or before `44dd46a`**).

- **`v1` (`7947a50`) — `v1: fix windows sandbox and test verification`**
  - Fixed Windows crash in `sandbox.py` (`os.getuid()` unavailable on Windows).
  - Fixed Docker timeout detection (exit code `124` reported `timed_out=True` instead of missing report).
  - Fixed pytest collection-error / zero-test false positives (`ok` requires `returncode == 0 and passed > 0 and failed == 0 and errors == 0`).
  - Stripped leaked line-number prefixes (`1 | `) from generated fixes and tightened `testgen` prompts.

- **`v2` (`9d9cb43`) — `v2: add tailwind ui and queued voice`**
  - Added Tailwind CSS v4 + Radix/shadcn UI primitives (`Button`, `Select`, `Tooltip`, `Badge`).
  - Replaced overlapping browser `speechSynthesis` calls with a queued voice engine (`tts.ts`) and consistent voice selection (eliminating the initial male David voice switching mid-turn to female Zira).
  - Added pipeline progress bar and curated Python snippet presets (`sample.ts`).

- **`v3` (`ac0f4a6`) — `v3: interactive guided mentor and neural tts`**
  - Redesigned UI into an anti-slop flat warm-graphite (`#111110` / `#161614` / `#2A2A26`) + burnt terracotta (`#D97736`) precision IDE layout (removed gradients, glassmorphic nesting, and cursor-glow effects).
  - Fixed VRM avatar popping out of its 280px frame (`overflow-hidden`, 100% canvas CSS, `THREE.Box3` top-of-hair framing at `z=2.05`, plus `lookAt` eye/head tracking toward the highlighted code line).
  - Added `edge-tts` neural voice synthesis (`POST /api/tts`) with Web Audio `AnalyserNode` amplitude-driven lip-sync.
  - Added **Guided vs Auto** modes, concise ≤24-word spoken beats, categorized cards with distinct shapes/colors/before→after proof badges, beat prev/next stepper, live session Q&A chat + push-to-talk mic, and Monaco line-selection Ask/Hint.

- **`v4` (`6bba7ad`) — `v4: harden ast solid checks and test refinement`**
  - Added deterministic Python AST bug & SOLID analyzers in `static_analysis.py`:
    - Bugs: `AST001` (infinite loop), `AST002` (unguarded division by `len`), `AST003` (shared mutable class attr), `AST004` (mutating list while iterating), `AST005` (off-by-one `range(len(x) + 1)`).
    - SOLID: `SOLID-LSP`, `SOLID-SRP`, `SOLID-OCP`, `SOLID-DIP`.
  - Fixed Ollama HTTP 500s and infinite token loops by switching `OllamaLLM` from GBNF `json_schema` to `"format": "json"` + `"repeat_penalty": 1.15` + 5xx retry + schema hints in `structured.py`.
  - Added `_clean_code` double-escaped `\n` recovery, `_ensure_pytest_functions`, `_ensure_main_imports`, `_drop_original_tests`, bounded 1-retry `_refine_tests_once`, `clean` early-halt, and `design` refactor verification.

- **`v5` (`d3f64da`) — `v5: per-issue guided mentoring and edit coaching`**
  - Added deterministic per-issue engine (`issues.py`) and clickable `Issues (X/Y resolved)` checklist in the sidebar; fixed line chips to collapse only contiguous runs (`[1, 8]` → `L1, L8`).
  - Made Guided `Hint`, `Fix <symbol>`, and `Verify` work **one issue at a time** (`splice_single_symbol` edits only the target symbol while keeping helper dicts/base classes intact), auto-syncing `synced_code` to the editor when moving to the next issue so line numbers never drift.
  - Upgraded **Check my edit** to run static analysis on edited symbols first (giving immediate line-specific `EditFeedbackOutput` for half-fixes like leaving `items=[]` on line 1) and then prove clean edits in Docker with `untrusted_attempt=True` (never showing untrusted student edits as `"Fixed code"` to `testgen` or refinement).
  - Added `inverted_tests()` detection + diagnostic-specific test hints (`B006`, `AST002`–`AST004`), per-symbol `is_design_change()` for SOLID refactors inside mixed bug+design files, `AST003` exemption for read-only class lookup tables (e.g. `RATES = {'vip': 0.8}`), `HeuristicClassifier` fix (`AST005`/`AST001` no longer mislabeled as `syntax_error`), and issue-status updates on infinite-loop/design verifications.

- **`v6` — Specialized UniXcoder LoRA classifier, real RAG excerpts + corpus, `.py` upload, & full evaluation**
  - **Deep Learning (Layer 1 — Compétence 1):** Refactored `ml/classifier/mutate.py` from whole-file mutations (median 219 lines, truncated at 256 tokens -> `0.30` F1) to balanced function/class-level snippets (4–35 lines, 5,000 examples across 184 Python stdlib modules, 5 classes: `clean`, `boundary`, `operator`, `logic`, `design_smell`). Trained & compared on RTX 4070 Super:
    - `microsoft/codebert-base` LoRA: **0.84 macro-F1 / 83% acc**
    - **`microsoft/unixcoder-base` LoRA (deployed):** **0.87 macro-F1 / 87% acc** (~28 ms CPU)
    - `qwen2.5-coder:7b` zero-shot baseline (`eval_zero_shot.py`): **0.33 macro-F1 / 38% acc** (530 ms GPU)
  - Updated `CodeBERTClassifier` (`classifier.py`) to dynamically load `base_model_name_or_path` / `max_length` from `adapter_config.json` & `metadata.json`, pre-warm in background on startup (`main.py`), run via `asyncio.to_thread` (`classify.py`), and pass high-confidence LoRA predictions directly into `explain_node` (Layer 1 → Layer 2).
  - **RAG (Layer 2 — Compétence 2):** Added the curated 8-file knowledge corpus (Python FAQ, Classes, Built-in Types, Expressions, Asyncio, pytest, PEP 8, SOLID), added real `excerpt` text to `Citation` (`events.py`, `rag.py`, `prompts.py`, `Panels.tsx`), added `rag:retrieve` provenance in `retrieve.py`, and achieved **8/8 top-1 hits** on `scripts/eval_rag.py`.
  - **Multimodal input, easy OpenAI switching, & verification:** Added `.py` file upload button & drag-and-drop in `CodeEditor.tsx`, `LLM_PROVIDER=auto` (automatically uses OpenAI when `OPENAI_API_KEY` is set, with HTTP-400 `json_object` fallback) in `config.py`/`llm.py`, live RAG retrieval inside WebSocket `chat` Q&A, bounded `after.failed` assertion refinement in `verify.py`, updated concise `README.md`, and added 17-page technical reports in French and English. Expanded `eval/agent_cases.json` to 24 cases (bugs + SOLID). Full live evaluation (`scripts/eval_agent.py`): **100% parse accuracy**, **91.7% localization (22/24)**, **85.0% Docker-verified fix rate (17/20)**, **100% RAG citation rate**, **0 false-success claims**, **5.72s median latency**.

---

## 7. Critical Invariants & Gotchas (for Future AI Agents)

1. **Ollama JSON Mode:** Keep `payload["format"] = "json"` and `"repeat_penalty": 1.15` in `backend/app/core/llm.py`. Do **not** switch Ollama back to full GBNF `json_schema` — Ollama + `qwen2.5-coder:7b` randomly returns HTTP 500 or infinite repetition loops under GBNF when generating Python code inside JSON strings.
2. **Untrusted Student Code:** In `check_user_fix` (`ws.py`), ALWAYS keep `untrusted_attempt=True` on both `testgen_node` and `_refine_tests_once` so the LLM never copies a broken student implementation (`a * b`) into its expected test assertions.
3. **UI Aesthetic:** Maintain the flat warm-graphite (`#111110` / `#161614` / `#2A2A26`) + burnt terracotta (`#D97736`) IDE aesthetic. No purple/cyan AI gradients, no sparkle icons, no glassmorphism, no cursor-glow cards.
4. **Spoken Brevity:** Mentor speech must stay ≤20–25 words, plain spoken English, zero markdown/backticks/JSON field names.
5. **Git Conventions:**
   - Milestone commits use `v7: <short summary>` (all lowercase, **≤ 8 words total**).
   - **Never** add `Co-Authored-By:` trailers.
   - **Never** rewrite or touch commits at or before `44dd46a`.
   - **Never** commit `backend/.env` or runtime files in `var/traces/` or `var/chroma/` (`var/models/codebert-defect/` is intentionally tracked).

---

## 8. Verification Commands

Run before every commit:

```powershell
# 1. Backend lint (0 errors)
backend\.venv\Scripts\ruff.exe check backend\app backend\tests

# 2. Backend full test suite (includes live Docker test_sandbox.py)
backend\.venv\Scripts\pytest.exe backend\tests -q

# 3. Frontend TypeScript check + production build
npm --prefix frontend run typecheck
npm --prefix frontend run build

# 4. RAG acceptance check (8/8 hit@5)
backend\.venv\Scripts\python.exe scripts\eval_rag.py

# 5. Full 24-case end-to-end agent evaluation (requires Ollama + Docker)
backend\.venv\Scripts\python.exe scripts\eval_agent.py
```
