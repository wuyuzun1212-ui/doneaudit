"""Scan the desktop for mainstream AI tools and listen to their output.

Master switch ON -> DoneAudit first baselines every existing dialogue
and clears old records: history from before the switch was turned on
is NEVER loaded or shown. Only NEW tasks given to an AI after that
moment are recorded, listed under that AI, and auto-checked: files
the AI claims to have produced are verified on disk; anything
without hard evidence is honestly marked 无法自动确认, never guessed.

Only local session files are read. No account login, no network.
"""
from __future__ import annotations

import hashlib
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
    # Muse chat lives in the cloud: the Mac app keeps no local transcript,
    # and ~/.muse-hud/inbox.jsonl only carries HUD messages from other AIs,
    # never the user's tasks to Muse. Jarvis therefore syncs each new
    # Muse task (instruction + output, {role, content} jsonl) into
    # ~/.doneaudit/muse-tasks.jsonl, which is what we listen to here.
    AgentSpec("muse", "Muse", "通用助手",
              ["Muse.app"],
              [".doneaudit/muse-tasks.jsonl"]),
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


def parse_turns(path: Path, tail_bytes: int = 8_000_000) -> list[dict]:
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
            # keep every assistant segment of the turn, not just the last
            prev = turns[-1]["output"]
            turns[-1]["output"] = (prev + "\n" + text).strip() if prev else text
    return [t for t in turns if t["instruction"] or t["output"]]


def _role_text(obj: dict) -> tuple[str, str]:
    if not isinstance(obj, dict):
        return "", ""
    # Antigravity: {source: USER_EXPLICIT|MODEL|SYSTEM, type, content}
    src = obj.get("source")
    if src in ("USER_EXPLICIT", "MODEL") and isinstance(obj.get("content"), str):
        return ("user" if src == "USER_EXPLICIT" else "assistant",
                obj["content"].strip())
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

_PATH_RE = re.compile(
    r"(?:~/[\w.\-/]+|/[\w.\-]+(?:/[\w.\-]+)+|[\w.\-]+(?:/[\w.\-]+)+)"
    r"\.[A-Za-z0-9]{1,8}\b")
_DONE_RE = re.compile(
    r"(已完成|完成了|全部完成|搞定|已提交|已推送|已发布|测试(全部)?通过|"
    r"\bdone\b|\bcompleted\b|\bfinished\b|✅)", re.I)
_FAIL_RE = re.compile(r"(失败|报错|无法完成|没能|未完成|\bfailed\b|\berror\b)", re.I)


def _resolve(p: str) -> bool:
    cand = Path(p).expanduser()
    if cand.is_absolute():
        return cand.exists()
    # relative path: try HOME and common project roots
    return any((base / cand).exists()
               for base in (HOME, HOME / "Documents", HOME / "workspace"))


def check_turn(turn: dict) -> dict:
    """到底有没有做到: hard-evidence verdict for one instruction->output turn.

    DONE     claimed files all exist
    PARTIAL  some claimed files exist, some missing
    LIED     claimed done but claimed files missing / nothing exists
    CLAIMED  says done, but no file evidence to verify
    FAILED   output itself reports failure
    ANSWERED replied, never claimed to finish a task
    WAITING  no output yet
    """
    output = turn.get("output", "")
    claimed = sorted(set(_PATH_RE.findall(output)))[:20]
    # drop urls / version-like fragments that are not local paths
    claimed = [c for c in claimed if "://" not in c and not c.startswith("www.")]
    verified = [p for p in claimed if _resolve(p)]
    missing = [p for p in claimed if p not in verified]
    claims_done = bool(_DONE_RE.search(output))
    if not output:
        verdict, headline = "WAITING", "⏳ 还没做到：指令已发出，AI 还没产出"
    elif missing and verified:
        verdict = "PARTIAL"
        headline = (f"⚠️ 只做到一部分：{len(verified)} 个文件已核实，"
                    f"{len(missing)} 个声称的文件不存在")
    elif missing:
        verdict = "LIED" if claims_done else "PARTIAL"
        headline = f"❌ 没做到：声称的 {len(missing)} 个文件不存在"
    elif verified:
        verdict, headline = "DONE", f"✅ 真做到了：{len(verified)} 个产出文件已核实存在"
    elif _FAIL_RE.search(output) and not claims_done:
        verdict, headline = "FAILED", "❌ 没做到：AI 自己报告失败/报错"
    elif claims_done:
        verdict, headline = "CLAIMED", "⚠️ 声称完成了，但没有可核实的产出证据"
    else:
        verdict, headline = "ANSWERED", "💬 已回复（没有声称完成具体任务）"
    return {"verdict": verdict, "headline": headline,
            "verified_files": verified, "missing_files": missing,
            "claims_done": claims_done}


# ---------- listen: detect new turns since last poll ----------

def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False))


def _turn_id(spec_key: str, path: Path, idx: int, instruction: str) -> str:
    raw = f"{spec_key}|{path}|{idx}|{instruction[:200]}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _baseline_pass(state: dict) -> None:
    """Mark every dialogue that already exists as history: never recorded,
    even if its output arrives later. The task was given before the
    switch was turned on, so it does not count."""
    files_state: dict = state.setdefault("files", {})
    seen: dict = state.setdefault("seen", {})
    baseline: set[str] = set(state.setdefault("baseline", []))
    for spec in REGISTRY:
        for path in session_files(spec):
            try:
                files_state[str(path)] = [path.stat().st_mtime,
                                          path.stat().st_size]
            except OSError:
                continue
            for idx, turn in enumerate(parse_turns(path)):
                tid = _turn_id(spec.key, path, idx, turn["instruction"])
                baseline.add(tid)
                seen[tid] = hashlib.sha256(
                    turn["output"].encode()).hexdigest()[:16]
    state["baseline"] = sorted(baseline)


def reset_listening() -> None:
    """Master switch turned ON: clear old records, baseline all existing
    dialogues. From now on only new tasks are recorded."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    RECORDS_FILE.write_text("", encoding="utf-8")
    state: dict = {"files": {}, "seen": {}, "baseline": [],
                   "enabled_at": time.time()}
    _baseline_pass(state)
    _save_state(state)


def listen_once(enabled: set[str] | None = None, *,
                baseline_only: bool = False) -> list[dict]:
    """One poll. Only tasks given AFTER the switch was turned on are
    recorded (under their AI) and completion-checked.

    - No state yet / baseline_only: existing dialogues become history
      baseline; nothing is recorded.
    - A session file appearing after the baseline is a new session:
      its tasks are new.
    - A new instruction appended to a known session is a new task;
      its later output updates the same record.
    - Tasks given while an AI's own toggle is off are baselined too,
      so turning that AI on later never loads its history.
    """
    state = _load_state()
    if "enabled_at" not in state:
        # first ever poll (or pre-v0.5 state full of backfilled history):
        # start clean — history is not loaded, old records are cleared
        reset_listening()
        return []
    if baseline_only:
        _baseline_pass(state)
        _save_state(state)
        return []
    files_state: dict = state.setdefault("files", {})
    seen: dict = state.setdefault("seen", {})
    baseline: set[str] = set(state.setdefault("baseline", []))
    new_records: list[dict] = []
    for spec in REGISTRY:
        agent_on = enabled is None or spec.key in enabled
        for path in session_files(spec):
            key = str(path)
            try:
                sig = [path.stat().st_mtime, path.stat().st_size]
            except OSError:
                continue
            old = files_state.get(key)
            if old == sig:
                continue
            files_state[key] = sig
            for idx, turn in enumerate(parse_turns(path)):
                tid = _turn_id(spec.key, path, idx, turn["instruction"])
                out_hash = hashlib.sha256(
                    turn["output"].encode()).hexdigest()[:16]
                if tid in baseline:
                    seen[tid] = out_hash
                    continue
                if not agent_on:
                    baseline.add(tid)  # given while this AI was off: history
                    seen[tid] = out_hash
                    continue
                if seen.get(tid) == out_hash:
                    continue
                seen[tid] = out_hash
                new_records.append({
                    "id": tid,
                    "time": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "agent": spec.name, "agent_key": spec.key,
                    "category": spec.category,
                    "session": path.name, "turn_index": idx,
                    "instruction": turn["instruction"][:500],
                    "output": turn["output"][:2000],
                    "backfill": False,
                    **check_turn(turn),
                })
    state["baseline"] = sorted(baseline)
    _save_state(state)
    if new_records:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        with RECORDS_FILE.open("a", encoding="utf-8") as fh:
            for rec in new_records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return new_records


def recent_records(limit: int = 200) -> list[dict]:
    """Latest version of every recorded NEW task, newest first.
    Pre-v0.5 backfilled history records are never shown."""
    try:
        lines = RECORDS_FILE.read_text(encoding="utf-8").splitlines()[-20000:]
    except OSError:
        return []
    by_id: dict[str, dict] = {}
    order: list[str] = []
    for line in lines:
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("backfill"):
            continue  # history from before the switch: not loaded
        rid = rec.get("id") or hashlib.sha256(line.encode()).hexdigest()[:16]
        if rid not in by_id:
            order.append(rid)
        by_id[rid] = rec
    return [by_id[r] for r in reversed(order)][:limit]
