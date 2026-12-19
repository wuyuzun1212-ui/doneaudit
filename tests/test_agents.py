import json

from doneaudit import agents


def _setup(tmp_path, monkeypatch):
    monkeypatch.setattr(agents, "HOME", tmp_path)
    monkeypatch.setattr(agents, "STATE_DIR", tmp_path / ".doneaudit")
    monkeypatch.setattr(agents, "STATE_FILE", tmp_path / ".doneaudit" / "listen-state.json")
    monkeypatch.setattr(agents, "RECORDS_FILE", tmp_path / ".doneaudit" / "records.jsonl")
    sess = tmp_path / ".codex" / "sessions" / "2026" / "12" / "19"
    sess.mkdir(parents=True)
    return sess / "rollout-1.jsonl"


def _line(role, text):
    return json.dumps({"type": "response_item",
                       "payload": {"type": "message", "role": role,
                                   "content": [{"type": "output_text", "text": text}]}})


def test_scan_finds_codex(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    f.write_text(_line("user", "hi") + "\n")
    found = agents.scan()
    assert [a["key"] for a in found] == ["codex"]
    assert found[0]["category"] == "编程 Agent"


def test_history_not_loaded_only_new_tasks_recorded(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    real = tmp_path / "out.md"
    real.write_text("done")
    # history before the switch: never recorded, even when output lands later
    f.write_text(_line("user", "旧任务") + "\n")
    agents.reset_listening()  # master switch ON
    assert agents.listen_once() == []
    assert agents.recent_records() == []
    with f.open("a") as fh:
        fh.write(_line("assistant", f"已完成 {real}") + "\n")
    assert agents.listen_once() == []  # old task's late output: still history
    # new task given after the switch: recorded under Codex, checked
    with f.open("a") as fh:
        fh.write(_line("user", "写报告") + "\n")
    first = agents.listen_once()
    assert len(first) == 1 and first[0]["verdict"] == "WAITING"
    assert first[0]["agent_key"] == "codex" and not first[0]["backfill"]
    with f.open("a") as fh:
        fh.write(_line("assistant",
                       f"已完成，报告在 {real}，还有 {tmp_path}/missing.md") + "\n")
    recs = agents.listen_once()
    assert len(recs) == 1 and recs[0]["id"] == first[0]["id"]
    assert recs[0]["instruction"] == "写报告"
    assert recs[0]["verdict"] == "PARTIAL" and recs[0]["missing_files"]
    assert len(agents.recent_records()) == 1
    assert agents.listen_once() == []  # no change, no duplicate


def test_new_session_file_after_switch_is_new_task(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    f.write_text(_line("user", "旧会话") + "\n" + _line("assistant", "旧回复") + "\n")
    agents.reset_listening()
    # user opens a brand-new Codex conversation after turning the switch on
    f2 = f.parent / "rollout-2.jsonl"
    f2.write_text(_line("user", "新任务") + "\n" + _line("assistant", "全部完成了") + "\n")
    recs = agents.listen_once()
    assert len(recs) == 1
    assert recs[0]["instruction"] == "新任务" and recs[0]["verdict"] == "CLAIMED"


def test_task_while_agent_off_not_loaded_when_turned_on(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    f.write_text(_line("user", "旧的") + "\n")
    agents.reset_listening()
    with f.open("a") as fh:  # Codex toggle off while this task happens
        fh.write(_line("user", "关着时的任务") + "\n")
        fh.write(_line("assistant", "全部完成了") + "\n")
    assert agents.listen_once(enabled=set()) == []
    assert agents.listen_once() == []  # turning Codex on: no history load
    assert agents.recent_records() == []


def test_reset_clears_old_records_and_backfill_never_shown(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    f.write_text(_line("user", "hi") + "\n")
    agents.STATE_DIR.mkdir(parents=True, exist_ok=True)
    agents.RECORDS_FILE.write_text(
        json.dumps({"id": "old", "backfill": True, "agent": "Codex"}) + "\n")
    assert agents.recent_records() == []  # old backfilled history hidden
    agents.reset_listening()
    assert agents.RECORDS_FILE.read_text() == ""


def test_muse_bridge_file_new_tasks_recorded(tmp_path, monkeypatch):
    # Muse chat is cloud-only; Jarvis syncs tasks into the bridge file.
    _setup(tmp_path, monkeypatch)
    agents.reset_listening()  # switch ON, no bridge file yet
    bridge = tmp_path / ".doneaudit" / "muse-tasks.jsonl"
    bridge.parent.mkdir(parents=True, exist_ok=True)
    bridge.write_text(
        json.dumps({"role": "user", "content": "把演示删了"}, ensure_ascii=False) + "\n"
        + json.dumps({"role": "assistant", "content": "演示删了，已推送"},
                     ensure_ascii=False) + "\n")
    recs = agents.listen_once()
    assert len(recs) == 1
    assert recs[0]["agent_key"] == "muse" and recs[0]["agent"] == "Muse"
    assert recs[0]["instruction"] == "把演示删了"
    assert recs[0]["verdict"] == "CLAIMED"
    assert agents.listen_once() == []  # no duplicate on next poll
