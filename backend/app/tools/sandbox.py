"""Isolated execution of untrusted student code using Docker.

Hardening: no network, non-root user, read-only root filesystem, memory/CPU/pids
limits, wall-clock timeout. Results are parsed from pytest's JSON report - the
only source of truth for "test passed".
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field


class TestResult(BaseModel):
    name: str
    outcome: str
    message: str | None = None


class SandboxResult(BaseModel):
    ok: bool
    exit_code: int | None = None
    tests: list[TestResult] = Field(default_factory=list)
    passed: int = 0
    failed: int = 0
    errors: int = 0
    duration: float | None = None
    stdout_tail: str = ""
    timed_out: bool = False
    error: str | None = None

    @property
    def summary(self) -> str:
        if self.error:
            return f"sandbox error: {self.error}"
        if self.timed_out:
            return "tests timed out"
        return f"{self.passed} passed, {self.failed} failed, {self.errors} errors"


class Sandbox(Protocol):
    async def run_tests(self, code: str, test_code: str) -> SandboxResult: ...


class DockerSandbox:
    def __init__(self, image: str, timeout: int = 20) -> None:
        self.image = image
        self.timeout = timeout

    def image_exists(self) -> bool:
        try:
            proc = subprocess.run(
                ["docker", "image", "inspect", self.image],
                check=False,
                capture_output=True,
                timeout=10,
            )
            return proc.returncode == 0
        except (subprocess.SubprocessError, OSError):
            return False

    async def run_tests(self, code: str, test_code: str) -> SandboxResult:
        if not self.image_exists():
            return SandboxResult(
                ok=False,
                error=f"sandbox image '{self.image}' not found; run: docker build -t {self.image} sandbox",
            )
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp)
            (workdir / "main.py").write_text(code, encoding="utf-8")
            (workdir / "test_main.py").write_text(test_code, encoding="utf-8")
            outdir = workdir / "out"
            outdir.mkdir()
            for path in workdir.iterdir():
                if path.is_file():
                    os.chmod(path, 0o644)
            os.chmod(workdir, 0o755)
            os.chmod(outdir, 0o777)

            user_args: list[str] = []
            if hasattr(os, "getuid") and hasattr(os, "getgid"):
                user_args = ["--user", f"{os.getuid()}:{os.getgid()}"]

            cmd = [
                "docker", "run", "--rm",
                "--network", "none",
                *user_args,
                "--memory", "256m",
                "--cpus", "0.5",
                "--pids-limit", "128",
                "--read-only",
                "--tmpfs", "/tmp:rw,size=64m",
                "-v", f"{workdir}:/workspace:ro",
                "-v", f"{outdir}:/out:rw",
                "-w", "/workspace",
                "-e", "PYTHONDONTWRITEBYTECODE=1",
                self.image,
                "timeout", str(self.timeout),
                "python", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                "--json-report", "--json-report-file=/out/report.json",
            ]
            try:
                proc = await asyncio.to_thread(
                    subprocess.run,
                    cmd,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout + 15,
                )
            except subprocess.TimeoutExpired:
                return SandboxResult(ok=False, timed_out=True)
            except OSError as exc:
                return SandboxResult(ok=False, error=str(exc))

            if proc.returncode == 124:
                return SandboxResult(
                    ok=False,
                    exit_code=proc.returncode,
                    stdout_tail=_tail(proc.stdout + proc.stderr),
                    timed_out=True,
                )

            report_path = outdir / "report.json"
            if not report_path.exists():
                return SandboxResult(
                    ok=False,
                    exit_code=proc.returncode,
                    stdout_tail=_tail(proc.stdout + proc.stderr),
                    error="pytest produced no JSON report",
                )
            report = json.loads(report_path.read_text(encoding="utf-8"))
            tests = [
                TestResult(
                    name=t.get("nodeid", "test"),
                    outcome=t.get("outcome", "unknown"),
                    message=_test_message(t),
                )
                for t in report.get("tests", [])
            ]
            collection_errors = [
                TestResult(
                    name=c.get("nodeid") or "collection",
                    outcome="error",
                    message=str(c.get("longrepr"))[-800:] if c.get("longrepr") else None,
                )
                for c in report.get("collectors", [])
                if c.get("outcome") == "failed"
            ]
            tests.extend(collection_errors)
            summary = report.get("summary", {})
            passed = int(summary.get("passed", 0))
            failed = int(summary.get("failed", 0))
            errors = int(summary.get("error", 0)) + len(collection_errors)
            return SandboxResult(
                ok=proc.returncode == 0 and passed > 0 and failed == 0 and errors == 0,
                exit_code=proc.returncode,
                tests=tests,
                passed=passed,
                failed=failed,
                errors=errors,
                duration=report.get("duration"),
                stdout_tail=_tail(proc.stdout + proc.stderr),
            )


def _test_message(test: dict) -> str | None:
    call = (test.get("call") or {}).get("longrepr")
    return str(call)[-800:] if call else None


def _tail(text: str, limit: int = 2000) -> str:
    return text[-limit:] if text else ""
