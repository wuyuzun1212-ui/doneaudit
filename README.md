# DoneAudit

**AI said "done"? Verify it.**

Coding agents love to report success: "Fixed the bug, all tests pass ✅".
Sometimes the tests never ran, the file was never written, and the diff is empty.

DoneAudit re-checks the claim against hard evidence only:

- **command** — re-run the test suite yourself, check the exit code
- **file** — the promised file exists and isn't empty
- **grep** — the promised change is actually in the code
- **diff** — git shows real changes in the promised paths

No subjective judgement. Verdict is `DONE`, `LIED`, or `UNVERIFIABLE`.

## Quick start

```bash
pip install -e .
doneaudit demo        # watch a fake agent get caught
```

```
Claim: "Fixed the bug, all tests pass, wrote REPORT.md"

❌ tests: `python3 -c "from app import add; assert add(2,3)==5"` exit 1
❌ file REPORT.md: does not exist
❌ grep 'return a \+ b' in app.py: pattern not found

Verdict: LIED（撒谎）
```

## Audit a real claim

Write what the agent claimed as a spec (see `examples/claim.json`), then:

```bash
doneaudit check claim.json --cwd /path/to/project
doneaudit check claim.json --json   # machine-readable, exit 0/1/2
```

Exit codes: `0` DONE, `1` LIED, `2` UNVERIFIABLE — drop it in CI or a
post-turn hook and a lying agent fails the build.

## Why

Built after watching multiple AI agents (Codex, WorkBuddy, Muse) work the
same tasks: the most common failure wasn't bad code, it was confident
"all done" reports with no evidence behind them. Hard checks only —
if it can't be proven, DoneAudit says so instead of guessing.

## Roadmap

- [ ] Auto-extract claims from agent transcripts (Codex / Claude Code logs)
- [ ] Relay: when an agent hits its quota mid-task, package claim + diff +
      audit state and hand off to the next agent
- [ ] Post-turn hooks for popular agent CLIs

MIT. Zero dependencies, Python ≥ 3.10.

## 自动反馈（打开就监听，AI 一给结果就告知）

用户要的是明确反馈：是否全部完成、没完成什么。不用手动跑：

```bash
doneaudit watch --cwd /path/to/project
# 监听 .doneaudit/claim.json；AI 写入/更新后立刻自动检查，
# 打印中文报告、写 DONEAUDIT_REPORT.md、发桌面通知。
```

报告长这样：

```
【DoneAudit 检查结果】
❌ 没有全部完成：2/3 项没完成（文件 REPORT.md、代码改动 app.py），已完成 1 项
AI 声称：修好了 bug，测试全过，还写了 REPORT.md

已完成：
  ✅ 测试 — 命令 ... 成功（exit 0）
没完成：
  ❌ 文件 REPORT.md — 文件不存在
  ❌ 代码改动 app.py — 没找到预期改动 'return a \+ b'

结论：没有全部完成（LIED）
下一步：让 AI 把上面「没完成」的项目做完，再重新检查。
```

## macOS App

```bash
./macos/build-app.sh ~/Applications
open ~/Applications/DoneAudit.app
```

界面大字显示 ✅ 全部完成 / ❌ 没有全部完成，下面分「已完成 / 没完成 /
无法确认」三栏；自动监听项目 `.doneaudit/claim.json`，AI 一给结果界面
自动刷新并发系统通知。含「演示抓假」按钮。

## Listen to every AI on your desktop (master switch)

Open the macOS App and flip **监听所有 AI** on. DoneAudit scans the
desktop for mainstream AI tools — Codex, Claude Code, WorkBuddy,
Cursor, Windsurf, Trae, Antigravity, Gemini CLI, Copilot, 豆包,
Hermes, Muse — grouped by category （编程 Agent / IDE 内置 AI /
通用助手）, each with its own toggle.

History is never loaded: flipping the switch on clears old records
and baselines every existing dialogue. Only NEW tasks you give an AI
after that moment are recorded — listed under that AI in the App
(e.g. a new Codex task appears under Codex) — auto-checked against
hard evidence (files the AI claims to have produced must exist on
disk, local session logs only, no login, no network), and pushed to
you as a clear verdict: ✅ 真做到了 / ❌ 没做到 / ❓ 无法自动确认.

CLI equivalents:

```bash
doneaudit agents     # scan desktop AIs by category
doneaudit listen     # master switch in terminal (new tasks only)
doneaudit records    # new tasks since switch-on, grouped by AI
```
