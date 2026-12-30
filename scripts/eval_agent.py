"""Agent evaluation harness (roadmap day 22).

Runs the mentor graph over curated buggy snippets and reports:
- localization accuracy: an expected line is highlighted by some event
- verified-fix rate: the verify node confirmed fail-before / pass-after
- no-false-success: never claims verification when the sandbox disagrees

Usage (provider comes from the environment / backend/.env):
    uv run --project backend python scripts/eval_agent.py
    LLM_PROVIDER=mock uv run --project backend python scripts/eval_agent.py --limit 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.agent.classifier import build_classifier  # noqa: E402
from app.agent.graph import MentorGraph  # noqa: E402
from app.agent.state import RunContext  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.core.llm import build_llm  # noqa: E402
from app.core.rag import KnowledgeBase  # noqa: E402
from app.core.tracing import Tracer  # noqa: E402
from app.schemas.events import AgentEvent, EventKind  # noqa: E402
from app.tools.sandbox import DockerSandbox  # noqa: E402

CASES = REPO_ROOT / "eval" / "agent_cases.json"


def _shared_deps(settings):
    return {
        "llm": build_llm(settings),
        "kb": KnowledgeBase(settings.resolved(settings.chroma_dir), settings.rag_collection),
        "sandbox": DockerSandbox(settings.sandbox_image, settings.sandbox_timeout_seconds),
        "classifier": build_classifier(
            settings.resolved(settings.classifier_dir), settings.classifier_enabled
        ),
    }


def _context(settings, deps: dict, session_id: str) -> RunContext:
    return RunContext(
        llm=deps["llm"],
        kb=deps["kb"],
        sandbox=deps["sandbox"],
        tracer=Tracer(session_id, settings.resolved(settings.trace_dir)),
        classifier=deps["classifier"],
    )


def _last_test_ok(events: list[AgentEvent], phase: str) -> bool | None:
    for event in reversed(events):
        if event.panel and event.panel.kind == "test_report":
            payload = event.panel.payload
            if payload.get("phase") == phase and "ok" in payload:
                return bool(payload["ok"])
    return None


def _score(case: dict, events: list[AgentEvent], elapsed_s: float) -> dict:
    highlighted = {
        line
        for event in events
        if event.highlight
        for line in event.highlight.lines
    }
    expected = set(case["expected_lines"])
    speech = " ".join(e.speech or "" for e in events)
    is_design = bool(case.get("is_design", False))
    verified_claim = "Verified." in speech or "Refactor verified." in speech
    after_ok = _last_test_ok(events, "after")
    before_ok = _last_test_ok(events, "before")
    truly_verified = (
        (after_ok is True)
        if is_design
        else (before_ok is False and after_ok is True)
    )
    reached_sandbox = before_ok is not None and after_ok is not None
    citations_count = sum(len(e.citations) for e in events)
    classifier_source = next(
        (
            e.panel.payload.get("source")
            for e in events
            if e.panel and e.panel.kind == "classifier"
        ),
        None,
    )
    return {
        "id": case["id"],
        "category": case["category"],
        "parse_ok": not any(
            e.kind == EventKind.speech and "can't parse" in (e.speech or "") for e in events
        ),
        "localized": bool(expected & highlighted),
        "highlighted": sorted(highlighted),
        "expected": sorted(expected),
        "verified_claim": verified_claim,
        "truly_verified": truly_verified,
        "reached_sandbox": reached_sandbox,
        "false_success": verified_claim and not truly_verified,
        "citations": citations_count,
        "classifier_source": classifier_source,
        "latency_s": round(elapsed_s, 2),
    }


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--out", type=Path, default=REPO_ROOT / "var" / "eval" / "agent_eval.json")
    parser.add_argument("--provider", default=None, help="override LLM_PROVIDER")
    args = parser.parse_args()

    settings = get_settings()
    if args.provider:
        settings = settings.model_copy(update={"llm_provider": args.provider})
    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.limit:
        cases = cases[: args.limit]

    print(f"provider={settings.llm_provider} model={settings.ollama_model} cases={len(cases)}")
    deps = _shared_deps(settings)
    # Warm up the classifier once so per-case latencies reflect steady-state serving
    deps["classifier"].classify("def ok():\n    return 1\n", [])
    results = []
    for index, case in enumerate(cases, 1):
        session_id = f"eval-{case['id']}-{uuid4().hex[:6]}"
        graph = MentorGraph(_context(settings, deps, session_id))
        t0 = time.perf_counter()
        events = [event async for event in graph.stream(case["code"], "main.py")]
        elapsed = time.perf_counter() - t0
        row = _score(case, events, elapsed)
        results.append(row)
        flags = "".join(
            marker
            for marker, ok in (
                ("P", row["parse_ok"] == case["parse_ok"]),
                ("L", row["localized"]),
                ("V", row["truly_verified"]),
                ("R", row["citations"] > 0),
            )
            if ok
        )
        print(
            f"[{index:>2}/{len(cases)}] {case['id']:<22} {flags:<4} {elapsed:5.1f}s "
            f"hl={row['highlighted']} exp={row['expected']}"
        )

    n = len(results)
    reachable = [r for r in results if r["localized"]]
    sandboxed = [r for r in results if r["reached_sandbox"]]
    latencies = [r["latency_s"] for r in results]
    summary = {
        "cases": n,
        "provider": settings.llm_provider,
        "model": settings.ollama_model if settings.llm_provider == "ollama" else settings.openai_model,
        "parse_accuracy": round(
            sum(r["parse_ok"] == c["parse_ok"] for r, c in zip(results, cases)) / n, 4
        ),
        "localization_accuracy": round(len(reachable) / n, 4),
        "verified_fix_rate": (
            round(sum(r["truly_verified"] for r in sandboxed) / len(sandboxed), 4)
            if sandboxed
            else None
        ),
        "verified_count": f"{sum(r['truly_verified'] for r in sandboxed)}/{len(sandboxed)}",
        "false_success": sum(r["false_success"] for r in results),
        "rag_citation_rate": round(
            sum(r["citations"] > 0 for r in sandboxed) / len(sandboxed), 4
        )
        if sandboxed
        else None,
        "median_latency_s": round(statistics.median(latencies), 2) if latencies else None,
        "mean_latency_s": round(statistics.mean(latencies), 2) if latencies else None,
        "by_category": dict(Counter(r["category"] for r in results)),
    }
    print(json.dumps(summary, indent=2))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"summary": summary, "results": results}, indent=2))
    print(f"saved -> {args.out}")


if __name__ == "__main__":
    asyncio.run(main())
