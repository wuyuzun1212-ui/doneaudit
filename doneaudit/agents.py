"""Scan the desktop for mainstream AI tools and listen to their output.

Master switch ON -> DoneAudit watches every detected AI's local session
logs. Each time an AI finishes a turn (user instruction -> AI output),
one record is appended, grouped by AI category, and auto-checked:
files the AI claims to have produced are verified on disk; anything
without hard evidence is honestly marked 无法自动确认, never guessed.

Only local session files are read. No account login, no network.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path.home()
STATE_DIR = HOME / ".doneaudit"
STATE_FILE = STATE_DIR / "listen-state.json"
RECORDS_FILE = STATE_DIR / "records.jsonl"


@dataclass
class AgentSpec:
    key: str
    name: str
    category: str  # 编程 Agent / IDE 内置 AI / 通用助手
    app_names: list[str] = field(default_factory=list)      # /Applications names
    session_globs: list[str] = field(default_factory=list)  # relative to HOME


# Mainstream AI tools with local session logs on macOS.
REGISTRY: list[AgentSpec] = [
    AgentSpec("codex", "Codex", "编程 Agent",
              ["Codex.app", "ChatGPT.app"],
              [".codex/sessions/**/*.jsonl", ".codex/archived_sessions/*.jsonl"]),
    AgentSpec("claude-code", "Claude Code", "编程 Agent",
              ["Claude.app"],
              [".claude/projects/**/*.jsonl"]),
    AgentSpec("workbuddy", "WorkBuddy", "编程 Agent",
              ["WorkBuddy.app"],
              [".workbuddy/projects/**/*.jsonl", ".workbuddy/**/*.jsonl",
               ".codebuddy/projects/**/*.jsonl"]),
    AgentSpec("cursor", "Cursor", "IDE 内置 AI",
              ["Cursor.app"],
              [".cursor/projects/**/*.jsonl",
               "Library/Application Support/Cursor/User/workspaceStorage/*/chatSessions/*.json"]),
    AgentSpec("windsurf", "Windsurf", "IDE 内置 AI",
              ["Windsurf.app"],
              [".codeium/windsurf/**/*.jsonl", ".windsurf/**/*.jsonl"]),
    AgentSpec("trae", "Trae", "IDE 内置 AI",
              ["Trae.app", "Trae CN.app"],
              [".trae/**/*.jsonl",
               "Library/Application Support/Trae/User/workspaceStorage/*/chatSessions/*.json"]),
    AgentSpec("antigravity", "Antigravity", "IDE 内置 AI",
              ["Antigravity.app"],
              [".antigravity/**/*.jsonl", ".gemini/antigravity/**/*.jsonl"]),
    AgentSpec("gemini-cli", "Gemini CLI", "编程 Agent",
              [],
              [".gemini/tmp/**/chats/*.json", ".gemini/history/**/*.jsonl"]),
    AgentSpec("copilot", "Muse", "IDE 内置 AI",
              [],
              [".copilot/**/*.jsonl",
               "Library/Application Support/Code/User/workspaceStorage/*/chatSessions/*.json"]),
    AgentSpec("doubao", "豆包", "通用助手",
              ["豆包.app", "Doubao.app"],
              ["Library/Application Support/Doubao/**/*.jsonl"]),
    AgentSpec("hermes", "Hermes", "编程 Agent",
              ["Hermes.app"],
              [".hermes/sessions/**/*.jsonl", ".hermes/**/*.jsonl"]),
    AgentSpec("muse", "Muse", "通用助手",
              ["Muse.app"],
              [".muse-hud/inbox.jsonl"]),
]


def _app_dirs() -> list[Path]:
    return [Path("/Applications"), HOME / "Applications"]


def session_files(spec: AgentSpec) -> list[Path]:
    out: list[Path] = []
    for pattern in spec.session_globs:
        out.extend(p for p in HOME.glob(pattern) if p.is_file())
    # newest first, cap the scan so a huge history stays fast
    out = sorted(set(out), key=lambda p: p.stat().st_mtime, reverse=True)
    return out[:200]


def scan() -> list[dict]:
    """Detect which mainstream AIs exist on this desktop, grouped by category."""
    found = []
    for spec in REGISTRY:
        app = next((str(d / a) for d in _app_dirs() for a in spec.app_names
                    if (d / a).exists()), None)
        files = session_files(spec)
        if app or files:
            found.append({
                "key": spec.key, "name": spec.name, "category": spec.category,
                "app": app, "session_files": len(files),
                "latest": (time.strftime("%m-%d %H:%M",
                           time.localtime(files[0].stat().st_mtime))
                           if files else None),
            })
    return found


# ---------- extract instruction -> output from a session log ----------

def _text_of(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(item.get("text") or item.get("content") or "")
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(p for p in parts if p)
    return ""


def parse_turns(path: Path, tail_bytes: int = 512_000) -> list[dict]:
    """Best-effort generic jsonl parse: Codex rollout / Claude Code / generic.

    Returns [{instruction, output}] pairs in order.
    """
    try:
        size = path.stat().st_size
        with path.open("rb") as fh:
            if size > tail_bytes:
                fh.seek(size - tail_bytes)
                fh.readline()  # drop partial line
            raw = fh.read().decode("utf-8", "replace")
    except OSError:
        return []
    turns: list[dict] = []
    pending_user = ""
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        role, text = _role_text(obj)
        if not text:
            continue
        if role == "user":
            if pending_user and turns and not turns[-1]["output"]:
                turns[-1]["instruction"] = pending_user
            pending_user = text
            turns.append({"instruction": text, "output": ""})
        elif role == "assistant" and turns:
            turns[-1]["output"] = text  # keep the final assistant text of the turn
    return [t for t in turns if t["instruction"] or t["output"]]


def _role_text(obj: dict) -> tuple[str, str]:
    if not isinstance(obj, dict):
        return "", ""
    payload = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
    # Codex rollout: {type: response_item, payload:{type:message, role, content}}
    # Claude Code:   {type: user|assistant, message:{role, content}}
    msg = payload.get("message") if isinstance(payload.get("message"), dict) else payload
    role = msg.get("role") or payload.get("role") or obj.get("role") or ""
    if role not in ("user", "assistant"):
        t = obj.get("type")
        if t in ("user", "assistant"):
            role = t
        else:
            return "", ""
    text = _text_of(msg.get("content") or payload.get("content") or obj.get("content"))
    # skip injected context blocks that are not the human's instruction
    if role == "user" and text.startswith(("<environment_context>", "<user_instructions>",
                                           "# AGENTS.md", "<system")):
        return "", ""
    return role, text.strip()


# ---------- auto-check one turn's output ----------

_PATH_RE = re.compile(r"(?:~|/[\w.\-]+|[\w.\-]+/)[\w.\-/]*\.[A-Za-z0-9]{1,8}\b")
_DONE_RE = re.compile(r"(已完成|完成了|搞定|done|completed|finished|✅)", re.I)


def check_turn(turn: dict) -> dict:
    """Hard-evidence check: claimed file paths must exist on disk."""
    output = turn.get("output", "")
    claimed = sorted(set(_PATH_RE.findall(output)))[:10]
    verified, missing = [], []
    for p in claimed:
        cand = Path(p).expanduser()
        if cand.is_absolute() and cand.exists():
            verified.append(p)
        elif cand.is_absolute():
            missing.append(p)
    if missing:
        verdict, headline = "LIED", f"❌ 没全部完成：声称的 {len(missing)} 个文件不存在"
    elif verified:
        verdict, headline = "DONE", f"✅ 有实证产出：{len(verified)} 个文件已核实存在"
    elif output:
        verdict, headline = "UNVERIFIABLE", "❓ 已记录产出，但没有可自动核实的证据"
    else:
        verdict, headline = "WAITING", "⏳ 指令已发出，AI 还没产出"
    return {"verdict": verdict, "headline": headline,
            "verified_files": verified, "missing_files": missing,
            "claims_done": bool(_DONE_RE.search(output))}


# ---------- listen: detect new turns since last poll ----------

def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False))


def listen_once(enabled: set[str] | None = None, *, baseline_only: bool = False) -> list[dict]:
    """One poll. Returns new records (instruction -> output -> check).

    First sight of a file only sets the baseline, so turning the switch
    on does not flood history; only new turns after that are recorded.
    """
    state = _load_state()
    new_records: list[dict] = []
    for spec in REGISTRY:
        if enabled is not None and spec.key not in enabled:
            continue
        for path in session_files(spec)[:30]:
            key = str(path)
            try:
                sig = [path.stat().st_mtime, path.stat().st_size]
            except OSError:
                continue
            old = state.get(key)
            state[key] = sig
            if old is None or baseline_only or sig == old:
                continue
            turns = parse_turns(path)
            if not turns:
                continue
            turn = turns[-1]
            rec = {
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                "agent": spec.name, "agent_key": spec.key,
                "category": spec.category,
                "session": path.name,
                "instruction": turn["instruction"][:300],
                "output": turn["output"][:1000],
                **check_turn(turn),
            }
            new_records.append(rec)
    _save_state(state)
    if new_records:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with RECORDS_FILE.open("a", encoding="utf-8") as fh:
            for rec in new_records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return new_records


def recent_records(limit: int = 50) -> list[dict]:
    try:
        lines = RECORDS_FILE.read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return list(reversed(out))
