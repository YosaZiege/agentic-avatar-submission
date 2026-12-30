# Defect classifier - run history

Task: 4-class defect typing of Python snippets (`clean`, `boundary`, `logic`, `operator`).
Base model: `microsoft/codebert-base` + LoRA. Dataset: 3,548 mutation examples
(train/val/test = 2801/343/404, split by project, boundary-heavy: 72% of train).

## Run 1 - Colab T4, weak recipe (3 epochs, r=8 attention-only, unweighted loss)

- Macro-F1 0.219, accuracy 0.78 - collapsed to the majority class (`boundary`).
- Only `f1_boundary` non-zero (0.877). Identical predictions at epochs 1 and 2.

## Run 2 - Colab T4, class-weighted loss (5 epochs, r=16 + classifier head, 256 tokens)

Val macro-F1 by epoch: 0.18 -> 0.20 -> 0.28 -> 0.27 -> **0.29** (best model = epoch 5).

Held-out test split (404 examples):

| class    | precision | recall | F1  | support |
|----------|-----------|--------|-----|---------|
| clean    | 0.16      | 0.33   | 0.22 | 30     |
| boundary | 0.82      | 0.34   | 0.48 | 298    |
| logic    | 0.15      | 0.71   | 0.25 | 34     |
| operator | 0.21      | 0.31   | 0.25 | 42     |

Accuracy 0.37, macro-F1 **0.30**. Confusion matrix (rows=true):

```
[[10,  8,  9,  3],
 [37, 102, 115, 44],
 [ 5,  2, 24,  3],
 [ 9, 12,  8, 13]]
```

Interpretation: learning signal is real (all classes non-zero, macro-F1 climbing), but the
fully balanced class weights over-correct - `boundary` is largely predicted as `logic`.

## Run 3 - Colab T4, softened weights (8 epochs, class weights ^ 0.5) - rejected

Accuracy rose to ~0.64, but `operator` F1 collapsed to 0. The soft weights let the model
ignore the rarest class entirely, so this recipe was rolled back.

## Run 4 - final adapter (run 2 recipe, retrained on T4, saved to var/models/codebert-defect)

Held-out test split (404 examples):

| class    | precision | recall | F1  | support |
|----------|-----------|--------|-----|---------|
| clean    | 0.17      | 0.40   | 0.24 | 30     |
| boundary | 0.87      | 0.28   | 0.42 | 298    |
| logic    | 0.16      | 0.71   | 0.27 | 34     |
| operator | 0.20      | 0.45   | 0.28 | 42     |

Accuracy 0.34, macro-F1 **0.30**. Confusion matrix (rows=true):

```
[[12,  5,  8,  5],
 [43, 82, 107, 66],
 [ 5,  2, 24,  3],
 [10,  5,  8, 19]]
```

All four classes are non-zero, which is the requirement for the agent's classifier hint;
the backend loads it (`source: codebert-lora`) and falls back to the heuristic if the
adapter or the ML extras are missing.

---

## Root-Cause Diagnosis of Runs 1–4 (`0.30` Macro-F1)

Inspecting the original whole-file mutation dataset (`3,548` examples) revealed two structural bottlenecks:
1. **Severe token truncation:** Median snippet length was **219 lines** (up to 2,601 lines), whereas `train.py` truncated every input at `max_length=256` tokens (~20 lines). Over 85% of mutations occurred past token 256 and were invisible to the model.
2. **Severe class imbalance:** `boundary` made up **72.8%** (`2,583 / 3,548`) while `clean` (`281`), `operator` (`316`), and `logic` (`368`) were starved.

## Upgraded Function/Class-Level Dataset (`v6`)

`ml/classifier/mutate.py` was refactored to extract self-contained functions and small classes (4–35 lines, median 10 lines, `<= 950` chars) from 184 Python 3.11 stdlib modules so **100% of every snippet and defect fits inside 256 tokens**, balanced across **5 classes** (`1,000` examples each = `5,000` total, strict project-level `80/10/10` split: `train=4,287 / val=236 / test=477`):
- `clean`, `boundary`, `operator`, `logic`, and **`design_smell`** (Python gotchas like mutable defaults, shared class attributes, mutating while iterating, PEP 8 `== None` / bare `except:` / `type()==`, and SOLID SRP smells).

## Model Comparison on Held-Out Unseen Modules (`test=477`)

All LoRA models trained on an RTX 4070 Super (`bf16`, `r=16`, `alpha=32`, `lr=2e-4`, cosine schedule, `weight_decay=0.01`, 6 epochs, ~2.5 min/run, 2.54% trainable parameters = 3.25M / 127.9M). Zero-shot LLM evaluated on a 200-example stratified sample (`40/class`) from the exact same `test_split.json`.

| Model | Dataset | Accuracy | Macro-F1 | Avg Latency | Params |
|---|---|---:|---:|---:|---|
| Run 4: `codebert-base` LoRA (prior) | Whole-file imbalanced (4-class) | 0.34 | 0.30 | ~30 ms (CPU) | 125M (LoRA) |
| Zero-shot `qwen2.5-coder:7b` (Ollama) | Function-level balanced (5-class) | 0.38 | 0.33 | 530 ms (GPU) | 7,600M |
| Run 5: `microsoft/codebert-base` LoRA | Function-level balanced (5-class) | 0.83 | 0.84 | ~28 ms (CPU) | 125M (LoRA) |
| **Run 6: `microsoft/unixcoder-base` LoRA (deployed)** | **Function-level balanced (5-class)** | **0.87** | **0.87** | **~28 ms (CPU)** | **125M (LoRA)** |

### Run 5 — `microsoft/codebert-base` + LoRA (`macro-F1: 0.84`, `accuracy: 0.83`)

| class | precision | recall | F1 | support |
|---|---:|---:|---:|---:|
| clean | 0.69 | 0.80 | 0.74 | 88 |
| boundary | 0.77 | 0.81 | 0.79 | 95 |
| design_smell | 0.96 | 0.94 | 0.95 | 87 |
| logic | 0.90 | 0.86 | 0.88 | 94 |
| operator | 0.88 | 0.78 | 0.83 | 113 |

Confusion matrix (rows=true, cols=pred):
```
[[70,  8,  1,  5,  4],
 [ 5, 77,  1,  4,  8],
 [ 4,  1, 82,  0,  0],
 [10,  3,  0, 81,  0],
 [13, 11,  1,  0, 88]]
```

### Run 6 — `microsoft/unixcoder-base` + LoRA (`macro-F1: 0.87`, `accuracy: 0.87`) — Selected & Deployed

| class | precision | recall | F1 | support |
|---|---:|---:|---:|---:|
| clean | 0.76 | 0.74 | 0.75 | 88 |
| boundary | 0.79 | 0.92 | 0.85 | 95 |
| design_smell | 0.99 | 0.99 | 0.99 | 87 |
| logic | 0.94 | 0.88 | 0.91 | 94 |
| operator | 0.87 | 0.82 | 0.85 | 113 |

Confusion matrix (rows=true, cols=pred):
```
[[65, 11,  0,  4,  8],
 [ 2, 87,  1,  0,  5],
 [ 1,  0, 86,  0,  0],
 [ 6,  4,  0, 83,  1],
 [11,  8,  0,  1, 93]]
```

### Zero-Shot LLM Baseline — `ollama:qwen2.5-coder:7b` (`macro-F1: 0.33`, `accuracy: 0.38`, `530 ms/sample`)

| class | precision | recall | F1 | support |
|---|---:|---:|---:|---:|
| clean | 0.26 | 0.93 | 0.41 | 40 |
| boundary | 0.56 | 0.12 | 0.20 | 40 |
| design_smell | 0.65 | 0.55 | 0.59 | 40 |
| logic | 0.60 | 0.07 | 0.13 | 40 |
| operator | 0.73 | 0.20 | 0.31 | 40 |

**Key takeaway:** On subtle defect typing, the fine-tuned 125M `UniXcoder + LoRA` model outperforms a 7B coding LLM zero-shot by **+0.54 macro-F1** (`0.87` vs. `0.33`) while running **19x faster** on CPU (`28 ms` vs. `530 ms` on GPU). When wired into `explain_node` alongside live Chroma RAG and Docker verification (`scripts/eval_agent.py`, 24 curated bug + SOLID cases), the full agent achieved **100% parse accuracy**, **91.7% localization accuracy (22/24)**, **85.0% Docker-verified fix rate (17/20)**, **100% RAG citation rate (8/8 top-1 on `eval_rag.py`)**, **0 false-success claims**, and **5.72s median end-to-end latency**.
