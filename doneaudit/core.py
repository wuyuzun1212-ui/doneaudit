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

    @property
    def passed(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == "pass"]

    @property
    def failed(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == "fail"]

    @property
    def unknown(self) -> list[CheckResult]:
        return [r for r in self.results if r.status == "unverifiable"]

    def headline(self) -> str:
        """One clear sentence a user can act on without reading the details."""
        total = len(self.results)
        if self.verdict == "DONE":
            return f"✅ 全部完成（{len(self.passed)}/{total} 项检查通过）"
        if self.verdict == "LIED":
            names = "、".join(r.name for r in self.failed)
            return (
                f"❌ 没有全部完成：{len(self.failed)}/{total} 项没完成"
                f"（{names}），已完成 {len(self.passed)} 项"
            )
        return (
            f"❓ 还不能确认是否完成：{len(self.unknown)}/{total} 项证据不足，"
            f"已完成 {len(self.passed)} 项"
        )

    def render(self) -> str:
        lines = [
            "【DoneAudit 检查结果】",
            self.headline(),
            f"AI 声称：{self.claim}",
            "",
        ]
        if self.passed:
            lines.append("已完成：")
            lines += [f"  ✅ {r.name} — {r.evidence}" for r in self.passed]
        if self.failed:
            lines.append("没完成：")
            lines += [f"  ❌ {r.name} — {r.evidence}" for r in self.failed]
        if self.unknown:
            lines.append("无法确认：")
            lines += [f"  ❓ {r.name} — {r.evidence}" for r in self.unknown]
        if not self.results:
            lines.append("没完成：没有可检查的项目，AI 没有给出可验证的完成证据。")
        verdict_cn = {"DONE": "全部完成", "LIED": "没有全部完成", "UNVERIFIABLE": "证据不足"}
        lines += ["", f"结论：{verdict_cn[self.verdict]}（{self.verdict}）"]
        if self.failed:
            lines.append("下一步：让 AI 把上面「没完成」的项目做完，再重新检查。")
        elif self.unknown or not self.results:
            lines.append("下一步：让 AI 补上可验证的证据（测试命令、文件或改动），再重新检查。")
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
        return CheckResult(name, "fail", f"命令 `{cmd}` 超时（{timeout} 秒没跑完）")
    tail = (p.stdout + p.stderr).strip().splitlines()
    last = tail[-1][:160] if tail else "（没有输出）"
    if p.returncode == 0:
        return CheckResult(name, "pass", f"命令 `{cmd}` 成功（exit 0）— {last}")
    return CheckResult(name, "fail", f"命令 `{cmd}` 失败（exit {p.returncode}）— {last}")


def check_file(path: str, cwd: Path, min_bytes: int = 1) -> CheckResult:
    p = cwd / path
    if not p.exists():
        return CheckResult(f"文件 {path}", "fail", "文件不存在")
    size = p.stat().st_size
    if size < min_bytes:
        return CheckResult(f"文件 {path}", "fail", f"文件存在但只有 {size} 字节，等于空文件")
    return CheckResult(f"文件 {path}", "pass", f"文件存在，{size} 字节")


def check_grep(pattern: str, path: str, cwd: Path) -> CheckResult:
    p = cwd / path
    if not p.exists():
        return CheckResult(f"代码改动 {path}", "fail", "文件不存在")
    text = p.read_text(errors="replace")
    if re.search(pattern, text):
        return CheckResult(f"代码改动 {path}", "pass", f"已找到预期改动 {pattern!r}")
    return CheckResult(f"代码改动 {path}", "fail", f"没找到预期改动 {pattern!r}")


def check_diff(cwd: Path, paths: list[str] | None = None) -> CheckResult:
    """The agent claimed it changed code — is there an actual git diff?"""
    try:
        p = _run("git status --porcelain", cwd, timeout=30)
    except subprocess.TimeoutExpired:
        return CheckResult("代码改动（git）", "unverifiable", "git 检查超时")
    if p.returncode != 0:
        return CheckResult("代码改动（git）", "unverifiable", "这里不是 git 仓库，没法核对改动")
    changed = [ln[3:] for ln in p.stdout.splitlines() if ln.strip()]
    if paths:
        missing = [x for x in paths if not any(c.endswith(x) for c in changed)]
        if missing:
            return CheckResult(
                "代码改动（git）", "fail", f"这些文件没有任何改动：{', '.join(missing)}"
            )
        return CheckResult("代码改动（git）", "pass", f"已改动：{', '.join(paths)}")
    if not changed:
        return CheckResult("代码改动（git）", "fail", "工作区干净，什么都没改")
    return CheckResult("代码改动（git）", "pass", f"共改动 {len(changed)} 个文件")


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
                CheckResult(str(kind), "unverifiable", "不认识这种检查，没法确认")
            )
    return report


def load_spec(path: Path) -> dict:
    return json.loads(path.read_text())
