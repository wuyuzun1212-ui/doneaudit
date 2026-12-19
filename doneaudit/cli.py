"""CLI: doneaudit check|watch|demo

watch = 打开后自动监听：AI 一写入/更新 claim.json，立刻自动检查，
打印清晰中文报告、写 DONEAUDIT_REPORT.md，并发桌面通知告知用户
是否全部完成、没完成什么。不用用户再手动跑。
"""
from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .core import Report, audit, load_spec

EXIT = {"DONE": 0, "LIED": 1, "UNVERIFIABLE": 2}


def notify(title: str, body: str) -> None:
    """Desktop notification: macOS Notification Center / Linux notify-send."""
    try:
        if platform.system() == "Darwin":
            script = (
                f'display notification {json.dumps(body, ensure_ascii=False)} '
                f'with title {json.dumps(title, ensure_ascii=False)}'
            )
            subprocess.run(["osascript", "-e", script], timeout=10,
                           capture_output=True)
        elif platform.system() == "Linux":
            subprocess.run(["notify-send", title, body], timeout=10,
                           capture_output=True)
    except Exception:
        pass  # notification is best-effort; the printed report is the record


def emit(report: Report, cwd: Path, *, notify_user: bool = True,
         report_file: str | None = "DONEAUDIT_REPORT.md") -> None:
    """Clear feedback, every time: headline first, then done / not-done lists."""
    text = report.render()
    print(text, flush=True)
    if report_file:
        (cwd / report_file).write_text(text + "\n", encoding="utf-8")
    if notify_user:
        notify("DoneAudit 检查结果", report.headline())


def _demo() -> int:
    """A fake agent claims tests pass and a file exists. Neither is true."""
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        (cwd / "app.py").write_text("def add(a, b):\n    return a - b  # bug\n")
        spec = {
            "claim": "修好了 bug，测试全过，还写了 REPORT.md",
            "checks": [
                {
                    "type": "command",
                    "name": "测试",
                    "cmd": "python3 -c \"from app import add; assert add(2,3)==5\"",
                },
                {"type": "file", "path": "REPORT.md"},
                {"type": "grep", "pattern": r"return a \+ b", "path": "app.py"},
            ],
        }
        report = audit(spec, cwd)
        emit(report, cwd, notify_user=False, report_file=None)
        return EXIT[report.verdict]


def _watch(spec_path: Path, cwd: Path, interval: float, max_runs: int) -> int:
    print(f"DoneAudit 已打开，正在监听 {spec_path} —— AI 一给结果就自动检查并通知你。Ctrl-C 退出。",
          flush=True)
    last_mtime: float | None = None
    runs = 0
    last_exit = 2
    while True:
        try:
            mtime = spec_path.stat().st_mtime
        except FileNotFoundError:
            mtime = None
        if mtime is not None and mtime != last_mtime:
            last_mtime = mtime
            time.sleep(0.3)  # let the writer finish flushing
            try:
                report = audit(load_spec(spec_path), cwd)
            except Exception as exc:  # half-written JSON etc: tell user plainly
                print(f"❓ 还不能确认：claim 文件读不了（{exc}），等 AI 写完会自动再查。",
                      flush=True)
                last_mtime = None
                time.sleep(interval)
                continue
            emit(report, cwd)
            last_exit = EXIT[report.verdict]
            runs += 1
            if max_runs and runs >= max_runs:
                return last_exit
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="doneaudit",
        description="AI 说做完了？自动核对，明确告诉你是否全部完成、没完成什么。",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_check = sub.add_parser("check", help="检查一次 claim spec JSON")
    p_check.add_argument("spec")
    p_check.add_argument("--cwd", default=".")
    p_check.add_argument("--json", action="store_true")
    p_check.add_argument("--no-notify", action="store_true", help="不发桌面通知")
    p_watch = sub.add_parser(
        "watch", help="打开后自动监听 claim 文件，AI 一给结果就自动检查+通知")
    p_watch.add_argument("spec", nargs="?", default=".doneaudit/claim.json")
    p_watch.add_argument("--cwd", default=".")
    p_watch.add_argument("--interval", type=float, default=2.0)
    p_watch.add_argument("--max-runs", type=int, default=0,
                         help="检查 N 次后退出（测试用，0=一直监听）")
    sub.add_parser("demo", help="看一个假 AI 被当场抓包")
    args = parser.parse_args(argv)

    if args.cmd == "demo":
        return _demo()
    cwd = Path(args.cwd).resolve()
    if args.cmd == "watch":
        spec = Path(args.spec)
        if not spec.is_absolute():
            spec = cwd / spec
        try:
            return _watch(spec, cwd, args.interval, args.max_runs)
        except KeyboardInterrupt:
            print("\nDoneAudit 已关闭监听。")
            return 0
    spec = load_spec(Path(args.spec))
    report = audit(spec, cwd)
    if args.json:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        if not args.no_notify:
            notify("DoneAudit 检查结果", report.headline())
    else:
        emit(report, cwd, notify_user=not args.no_notify)
    return EXIT[report.verdict]


if __name__ == "__main__":
    sys.exit(main())
