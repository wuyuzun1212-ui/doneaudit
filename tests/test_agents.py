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


def test_listen_records_new_turn_and_checks(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    real = tmp_path / "out.md"
    real.write_text("done")
    f.write_text(_line("user", "写报告") + "\n")
    first = agents.listen_once()  # every turn recorded, even waiting ones
    assert len(first) == 1 and first[0]["verdict"] == "WAITING"
    with f.open("a") as fh:
        fh.write(_line("assistant",
                       f"已完成，报告在 {real}，还有 {tmp_path}/missing.md") + "\n")
    recs = agents.listen_once()
    assert len(recs) == 1
    r = recs[0]
    assert r["agent"] == "Codex" and r["instruction"] == "写报告"
    assert r["verdict"] == "PARTIAL" and r["missing_files"]
    assert agents.recent_records()[0]["agent_key"] == "codex"
    assert agents.listen_once() == []  # no change, no duplicate record


def test_every_turn_recorded_and_checked(tmp_path, monkeypatch):
    f = _setup(tmp_path, monkeypatch)
    real = tmp_path / "ok.md"; real.write_text("x")
    f.write_text("\n".join([
        _line("user", "写 ok.md"), _line("assistant", f"已完成 {real}"),
        _line("user", "写 missing.md"),
        _line("assistant", f"已完成 {tmp_path}/missing.md"),
        _line("user", "聊聊天气"), _line("assistant", "今天下雨"),
        _line("user", "做个事"), _line("assistant", "全部完成了"),
        _line("user", "还没回的"),
    ]) + "\n")
    recs = agents.listen_once()  # first sight backfills EVERY turn
    assert len(recs) == 5 and all(r["backfill"] for r in recs)
    verdicts = [r["verdict"] for r in recs]
    assert verdicts == ["DONE", "LIED", "ANSWERED", "CLAIMED", "WAITING"]
    assert agents.listen_once() == []  # dedupe: no repeats
    # late reply updates the same record, not a duplicate
    with f.open("a") as fh:
        fh.write(_line("assistant", f"已完成 {real}") + "\n")
    upd = agents.listen_once()
    assert len(upd) == 1 and upd[0]["verdict"] == "DONE"
    assert upd[0]["id"] == recs[-1]["id"]
    assert len(agents.recent_records()) == 5
