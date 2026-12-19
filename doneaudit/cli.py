"""CLI: doneaudit check spec.json [--json] | doneaudit demo"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from .core import audit, load_spec


def _demo() -> int:
    """A fake agent claims tests pass and a file exists. Neither is true."""
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        (cwd / "app.py").write_text("def add(a, b):\n    return a - b  # bug\n")
        spec = {
            "claim": "Fixed the bug, all tests pass, wrote REPORT.md",
            "checks": [
                {
                    "type": "command",
                    "name": "tests",
                    "cmd": "python3 -c \"from app import add; assert add(2,3)==5\"",
                },
                {"type": "file", "path": "REPORT.md"},
                {"type": "grep", "pattern": r"return a \+ b", "path": "app.py"},
            ],
        }
        report = audit(spec, cwd)
        print(report.render())
        return 0 if report.verdict == "DONE" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="doneaudit",
        description='AI said "done"? Verify it against hard evidence.',
    )
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_check = sub.add_parser("check", help="audit a claim spec JSON file")
    p_check.add_argument("spec")
    p_check.add_argument("--cwd", default=".")
    p_check.add_argument("--json", action="store_true")
    sub.add_parser("demo", help="watch a fake agent get caught lying")
    args = parser.parse_args(argv)

    if args.cmd == "demo":
        return _demo()
    spec = load_spec(Path(args.spec))
    report = audit(spec, Path(args.cwd).resolve())
    print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) if args.json else report.render())
    return {"DONE": 0, "LIED": 1, "UNVERIFIABLE": 2}[report.verdict]


if __name__ == "__main__":
    sys.exit(main())
