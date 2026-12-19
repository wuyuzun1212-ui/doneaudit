import subprocess
import tempfile
import unittest
from pathlib import Path

from doneaudit.core import audit


class TestAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lied_when_test_fails(self):
        spec = {"claim": "tests pass", "checks": [
            {"type": "command", "name": "tests", "cmd": "python3 -c 'raise SystemExit(1)'"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "LIED")

    def test_done_when_all_pass(self):
        (self.cwd / "out.txt").write_text("hello")
        spec = {"claim": "wrote out.txt", "checks": [
            {"type": "file", "path": "out.txt"},
            {"type": "grep", "pattern": "hello", "path": "out.txt"},
            {"type": "command", "name": "ok", "cmd": "python3 -c 'pass'"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "DONE")

    def test_missing_file_is_lied(self):
        spec = {"claim": "wrote REPORT.md", "checks": [{"type": "file", "path": "REPORT.md"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "LIED")

    def test_empty_file_is_lied(self):
        (self.cwd / "empty.txt").write_text("")
        spec = {"claim": "wrote it", "checks": [{"type": "file", "path": "empty.txt"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "LIED")

    def test_grep_not_found_is_lied(self):
        (self.cwd / "a.py").write_text("return a - b\n")
        spec = {"claim": "fixed", "checks": [
            {"type": "grep", "pattern": r"return a \+ b", "path": "a.py"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "LIED")

    def test_diff_clean_tree_is_lied(self):
        subprocess.run(["git", "init", "-q"], cwd=self.cwd)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "-q", "--allow-empty", "-m", "init"], cwd=self.cwd)
        spec = {"claim": "changed code", "checks": [{"type": "diff"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "LIED")

    def test_diff_with_change_passes(self):
        subprocess.run(["git", "init", "-q"], cwd=self.cwd)
        (self.cwd / "new.py").write_text("x = 1\n")
        spec = {"claim": "changed code", "checks": [{"type": "diff", "paths": ["new.py"]}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "DONE")

    def test_no_checks_is_unverifiable(self):
        self.assertEqual(audit({"claim": "done", "checks": []}, self.cwd).verdict,
                         "UNVERIFIABLE")

    def test_unknown_check_is_unverifiable(self):
        spec = {"claim": "done", "checks": [{"type": "vibes"}]}
        self.assertEqual(audit(spec, self.cwd).verdict, "UNVERIFIABLE")


if __name__ == "__main__":
    unittest.main()


class TestClearChineseReport(unittest.TestCase):
    def test_headline_says_not_all_done_and_what(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            (cwd / "ok.txt").write_text("hi")
            spec = {"claim": "都做完了", "checks": [
                {"type": "file", "path": "ok.txt"},
                {"type": "file", "path": "REPORT.md"}]}
            report = audit(spec, cwd)
            self.assertIn("没有全部完成", report.headline())
            self.assertIn("REPORT.md", report.headline())
            text = report.render()
            self.assertIn("已完成：", text)
            self.assertIn("没完成：", text)
            self.assertIn("文件不存在", text)
            self.assertIn("下一步", text)

    def test_headline_all_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            (cwd / "ok.txt").write_text("hi")
            report = audit({"claim": "x", "checks": [
                {"type": "file", "path": "ok.txt"}]}, cwd)
            self.assertIn("全部完成（1/1", report.headline())
