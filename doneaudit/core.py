"""Core checks. Only hard evidence: commands re-run, files, git diff, grep.

No subjective judgement. A check either passes, fails, or cannot be verified.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class CheckResult:
    name: str
    status: str  # pass | fail | unverifiable
    evidence: str


@dataclass
class Report:
    claim: str
    results: list[CheckResult] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        if any(r.status == "fail" for r in self.results):
            return "LIED"
        if self.results and all(r.status == "pass" for r in self.results):
            return "DONE"
        return "UNVERIFIABLE"

    def to_dict(self) -> dict:
        return {
            "claim": self.claim,
            "verdict": self.verdict,
            "checks": [
                {"name": r.name, "status": r.status, "evidence": r.evidence}
                for r in self.results
            ],
        }

    def render(self) -> str:
        icon = {"pass": "✅", "fail": "❌", "unverifiable": "❓"}
        lines = [f'Claim: "{self.claim}"', ""]
        for r in self.results:
            lines.append(f"{icon[r.status]} {r.name}: {r.evidence}")
        verdict_cn = {"DONE": "真做完", "LIED": "撒谎", "UNVERIFIABLE": "证据不足"}
        lines += ["", f"Verdict: {self.verdict}（{verdict_cn[self.verdict]}）"]
        return "\n".join(lines)


def _run(cmd: str, cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout
    )


def check_command(name: str, cmd: str, cwd: Path, timeout: int = 120) -> CheckResult:
    """Re-run a command (e.g. the test suite) and check its exit code."""
    try:
        p = _run(cmd, cwd, timeout)
    except subprocess.TimeoutExpired:
        return CheckResult(name, "fail", f"`{cmd}` timed out after {timeout}s")
    tail = (p.stdout + p.stderr).strip().splitlines()
    last = tail[-1][:160] if tail else "(no output)"
    if p.returncode == 0:
        return CheckResult(name, "pass", f"`{cmd}` exit 0 — {last}")
    return CheckResult(name, "fail", f"`{cmd}` exit {p.returncode} — {last}")


def check_file(path: str, cwd: Path, min_bytes: int = 1) -> CheckResult:
    p = cwd / path
    if not p.exists():
        return CheckResult(f"file {path}", "fail", "does not exist")
    size = p.stat().st_size
    if size < min_bytes:
        return CheckResult(f"file {path}", "fail", f"exists but only {size} bytes")
    return CheckResult(f"file {path}", "pass", f"exists, {size} bytes")


def check_grep(pattern: str, path: str, cwd: Path) -> CheckResult:
    p = cwd / path
    if not p.exists():
        return CheckResult(f"grep {pattern!r} in {path}", "fail", "file does not exist")
    text = p.read_text(errors="replace")
    if re.search(pattern, text):
        return CheckResult(f"grep {pattern!r} in {path}", "pass", "pattern found")
    return CheckResult(f"grep {pattern!r} in {path}", "fail", "pattern not found")


def check_diff(cwd: Path, paths: list[str] | None = None) -> CheckResult:
    """The agent claimed it changed code — is there an actual git diff?"""
    try:
        p = _run("git status --porcelain", cwd, timeout=30)
    except subprocess.TimeoutExpired:
        return CheckResult("git diff", "unverifiable", "git status timed out")
    if p.returncode != 0:
        return CheckResult("git diff", "unverifiable", "not a git repository")
    changed = [ln[3:] for ln in p.stdout.splitlines() if ln.strip()]
    if paths:
        missing = [x for x in paths if not any(c.endswith(x) for c in changed)]
        if missing:
            return CheckResult(
                "git diff", "fail", f"no changes in: {', '.join(missing)}"
            )
        return CheckResult("git diff", "pass", f"changed: {', '.join(paths)}")
    if not changed:
        return CheckResult("git diff", "fail", "working tree clean — nothing changed")
    return CheckResult("git diff", "pass", f"{len(changed)} file(s) changed")


def audit(spec: dict, cwd: Path) -> Report:
    report = Report(claim=spec.get("claim", "done"))
    for check in spec.get("checks", []):
        kind = check.get("type")
        if kind == "command":
            report.results.append(
                check_command(
                    check.get("name", "command"),
                    check["cmd"],
                    cwd,
                    int(check.get("timeout", 120)),
                )
            )
        elif kind == "file":
            report.results.append(
                check_file(check["path"], cwd, int(check.get("min_bytes", 1)))
            )
        elif kind == "grep":
            report.results.append(check_grep(check["pattern"], check["path"], cwd))
        elif kind == "diff":
            report.results.append(check_diff(cwd, check.get("paths")))
        else:
            report.results.append(
                CheckResult(str(kind), "unverifiable", "unknown check type")
            )
    return report


def load_spec(path: Path) -> dict:
    return json.loads(path.read_text())
