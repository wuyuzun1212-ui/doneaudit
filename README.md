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
