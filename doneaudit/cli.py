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

from . import agents as agents_mod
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
    p_agents = sub.add_parser("agents", help="扫描桌面上有哪些主流 AI（按类别）")
    p_agents.add_argument("--json", action="store_true")
    p_listen = sub.add_parser(
        "listen", help="总开关：只记录开启后给 AI 的新任务，自动检查+通知，不载入历史")
    p_listen.add_argument("--once", action="store_true", help="只轮询一次（App 用）")
    p_listen.add_argument("--reset", action="store_true",
                          help="开关刚打开：清旧记录、已有对话作历史基线（App 用）")
    p_listen.add_argument("--baseline", action="store_true",
                          help="App 重开：已有对话作历史基线，保留开启后的记录")
    p_listen.add_argument("--json", action="store_true")
    p_listen.add_argument("--interval", type=float, default=5.0)
    p_listen.add_argument("--only", default="", help="只监听这些 key，逗号分隔")
    p_rec = sub.add_parser("records", help="看已记录的指令产出（按 AI 分组）")
    p_rec.add_argument("--json", action="store_true")
    p_rec.add_argument("--limit", type=int, default=200)
    args = parser.parse_args(argv)

    if args.cmd == "agents":
        found = agents_mod.scan()
        if args.json:
            print(json.dumps(found, ensure_ascii=False, indent=2))
        else:
            cur = None
            for a in found:
                if a["category"] != cur:
                    cur = a["category"]
                    print(f"\n【{cur}】")
                print(f"  {a['name']}：会话文件 {a['session_files']} 个"
                      + (f"，最近 {a['latest']}" if a["latest"] else ""))
            if not found:
                print("没扫描到主流 AI。")
        return 0
    if args.cmd == "records":
        recs = agents_mod.recent_records(args.limit)
        if args.json:
            print(json.dumps(recs, ensure_ascii=False, indent=2))
        else:
            cur = None
            for r in sorted(recs, key=lambda x: (x["category"], x["agent"],
                                                 x["time"])):
                if r["agent"] != cur:
                    cur = r["agent"]
                    print(f"\n【{r['category']} · {cur}】开启后的新任务")
                print(f"[{r['time']}] {r['headline']}")
                print(f"  指令：{r['instruction'][:120]}")
                print(f"  产出：{r['output'][:200]}")
            if not recs:
                print("开启后暂无新任务（历史对话不载入）。")
        return 0
    if args.cmd == "listen":
        enabled = ({k.strip() for k in args.only.split(",") if k.strip()}
                   or None)
        if args.reset:
            agents_mod.reset_listening()
        if args.once:
            new = agents_mod.listen_once(
                enabled, baseline_only=args.baseline)
            if args.json:
                print(json.dumps({"new": new,
                                  "agents": agents_mod.scan(),
                                  "records": agents_mod.recent_records(200)},
                                 ensure_ascii=False))
            else:
                for r in new:
                    print(f"{r['agent']} {r['headline']}")
            return 0
        agents_mod.reset_listening()  # 开关打开：不载入历史，只记新任务
        found = agents_mod.scan()
        print("DoneAudit 总开关已打开，监听："
              + "、".join(a["name"] for a in found)
              + "。只记录开启后的新任务，历史对话不载入。"
                "AI 一产出就自动记录+检查+通知。Ctrl-C 关闭。", flush=True)
        try:
            while True:
                for r in agents_mod.listen_once(enabled):
                    print(f"\n[{r['time']}] {r['category']} · {r['agent']}")
                    print(f"指令：{r['instruction'][:200]}")
                    print(f"产出：{r['output'][:400]}")
                    print(r["headline"], flush=True)
                    notify(f"DoneAudit · {r['agent']}", r["headline"])
                time.sleep(args.interval)
        except KeyboardInterrupt:
            print("\nDoneAudit 监听已关闭。")
            return 0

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
