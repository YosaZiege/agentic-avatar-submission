# ML track: defect classifier

Fine-tune a code Transformer to classify defects in Python snippets. This is the
"specialized Deep Learning model" deliverable of the project - it is separate
from the LLM, which is only used for language tasks.

## Data sources

1. **CodeXGLUE defect detection (Devign)** - binary defect labels on real functions.
2. **Mutation-labeled Python** (`mutate.py`) - automatically generated bugs with
   an operator label (boundary, operator, logic...), from any Python corpus
   (e.g. the Python standard library or the student's own exercise files).
3. Optional: **QuixBugs** for real-world buggy/fixed pairs.

Split by project/file, never by snippet, to avoid leakage.

## Pipeline

```bash
# Build mutation dataset from a Python corpus
uv run --project ../../backend python mutate.py --inputs ./corpus --out data/mutations.jsonl

# Train (LoRA adapter on CodeBERT)
uv run --project ../../backend --extra ml python train.py \
  --codexglue data/devign.jsonl \
  --mutations data/mutations.jsonl \
  --output ../../var/models/codebert-defect

# Resume an interrupted run from its last checkpoint
uv run --project ../../backend --extra ml python train.py \
  --mutations data/mutations.jsonl \
  --output ../../var/models/codebert-defect --resume

# Evaluate
uv run --project ../../backend python evaluate.py --adapter ../../var/models/codebert-defect
```

The backend loads the adapter through `app/agent/classifier.py` (same
`Classifier` protocol as the heuristic placeholder).

## Metrics reported

- macro-F1 and per-class F1 (binary defect + mutation type)
- confusion matrix
- comparison against the LLM zero-shot baseline (documented in the report)

## Training on Colab (T4 GPU)

Open `ml/colab_train.ipynb` in [Colab](https://colab.research.google.com) and set
**Runtime -> Change runtime type -> T4 GPU**. The notebook:

1. checks the GPU,
2. pulls the project (Drive zip or GitHub clone - sign in when prompted),
3. installs the ML dependencies,
4. unpacks `ml/classifier/data/mutations.jsonl.gz`,
5. trains (256-token context, class-weighted loss, LoRA r=16, 5 epochs),
6. evaluates on the held-out test split and saves the adapter back to Drive.

Bring the resulting `codebert-defect/` folder to `var/models/codebert-defect/`
and the backend loads it automatically (`classifier_dir` setting).
