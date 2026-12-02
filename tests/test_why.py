"""Tests for recovering the historical 'why' from DECISIONS.md and git history (`meet_your_code.why`)."""

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from meet_your_code.state import PlanError
from meet_your_code.teach import build as build_teach
from meet_your_code.why import build, main, parse_decisions_text

REPO_ROOT = Path(__file__).resolve().parent.parent


class WhyTest(unittest.TestCase):
    def test_parse_decisions_text_extracts_ids_titles_summaries_and_refs(self):
        sample = (
            "# Project Decisions\n\n"
            "## D-001 Local first (Erik, 2026-10-15)\n"
            "Runs locally on the user's machine with zero cloud setup. Follow-up in #8100.\n\n"
            "## D-002 Structure from parsing only (2026-10-15, PR #6)\n"
            "- Every box and arrow comes from tree-sitter parsing.\n"
            "- A model never invents structure (#8200).\n"
        )
        parsed = parse_decisions_text(sample)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["id"], "D-001")
        self.assertEqual(parsed[0]["title"], "Local first (Erik, 2026-10-15)")
        self.assertEqual(parsed[0]["summary"], "Runs locally on the user's machine with zero cloud setup.")
        self.assertEqual(parsed[0]["refs"], ["#8100"])

        self.assertEqual(parsed[1]["id"], "D-002")
        self.assertEqual(parsed[1]["refs"], ["#6", "#8200"])
        self.assertIn("tree-sitter parsing", parsed[1]["summary"])

    def test_own_repo_recovers_git_commits_and_optional_local_decisions(self):
        # A file the newest non-merge commit touched is always inside the history window;
        # a fixed file such as README.md drops out once 30 newer commits land.
        recent = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "log", "-1", "--no-merges", "--pretty=format:", "--name-only"],
            capture_output=True, text=True, check=True, timeout=30,
        ).stdout.splitlines()
        recent = next(line for line in recent if line.strip())
        result = build(
            REPO_ROOT,
            file_ids=["README.md", "src/meet_your_code/overview.py", recent],
        )
        self.assertTrue(result["is_git_repo"])
        self.assertGreater(len(result["recent_commits"]), 0)
        self.assertGreater(len(result["file_history"][recent]), 0)
        if (REPO_ROOT / "DECISIONS.md").is_file():
            self.assertEqual(result["decisions_file"], "DECISIONS.md")
            decision_ids = {d["id"] for d in result["decisions"]}
            self.assertTrue({"D-001", "D-002"} <= decision_ids)
        else:
            self.assertIsNone(result["decisions_file"])
            self.assertEqual(result["decisions"], [])

    def test_temp_git_repo_links_commits_decisions_and_pr_refs_to_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "demo-repo")
            root.mkdir()
            (root / "DECISIONS.md").write_text(
                "## D-010 Use environment variables for secrets (#404)\n"
                "Never hardcode API keys in source files.\n",
                encoding="utf-8",
            )
            (root / "auth.py").write_text(
                "import os\n\ndef get_key():\n    return os.getenv('SECRET_KEY')\n",
                encoding="utf-8",
            )
            subprocess.run(["git", "-C", str(root), "init"], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(root), "config", "user.email", "test@example.com"],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "-C", str(root), "config", "user.name", "Tester"],
                check=True,
                capture_output=True,
            )
            subprocess.run(["git", "-C", str(root), "add", "auth.py"], check=True, capture_output=True)
            subprocess.run(
                ["git", "-C", str(root), "commit", "-m", "feat: Read SECRET_KEY from env per D-010 (#404)"],
                check=True,
                capture_output=True,
            )

            why_data = build(root, file_ids=["auth.py"])
            self.assertTrue(why_data["is_git_repo"])
            self.assertEqual(len(why_data["decisions"]), 1)
            self.assertEqual(why_data["decisions"][0]["id"], "D-010")
            self.assertEqual(why_data["decisions"][0]["refs"], ["#404"])

            auth_commits = why_data["file_history"]["auth.py"]
            self.assertEqual(len(auth_commits), 1)
            self.assertEqual(auth_commits[0]["refs"], ["#404"])
            self.assertEqual(auth_commits[0]["decisions"], ["D-010"])
            self.assertIn("Read SECRET_KEY", auth_commits[0]["subject"])

            # Verify teach.build includes the recovered why payload automatically.
            teach_packet = build_teach(root)
            self.assertIn("why", teach_packet)
            self.assertEqual(teach_packet["why"]["decisions"][0]["id"], "D-010")
            self.assertEqual(
                teach_packet["why"]["file_history"]["auth.py"][0]["decisions"],
                ["D-010"],
            )

    def test_non_git_folder_without_decisions_succeeds_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "plain-folder")
            root.mkdir()
            (root / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            result = build(root, file_ids=["app.py"])
            self.assertFalse(result["is_git_repo"])
            self.assertIsNone(result["decisions_file"])
            self.assertEqual(result["decisions"], [])
            self.assertEqual(result["recent_commits"], [])
            self.assertEqual(result["file_history"], {"app.py": []})
            self.assertIn("No DECISIONS.md file or git commit history", result["vibe_summary"])

    def test_cli_outputs_json_and_fails_with_exit_2_on_missing_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "cli-dir")
            root.mkdir()
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([str(root)])
            self.assertEqual(code, 0)
            parsed = json.loads(out.getvalue())
            self.assertFalse(parsed["is_git_repo"])

            out_bad, err_bad = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_bad), contextlib.redirect_stderr(err_bad):
                bad_code = main([str(Path(tmp, "missing"))])
            self.assertEqual(bad_code, 2)
            self.assertEqual(out_bad.getvalue(), "")
            self.assertIn("meet_your_code.why:", err_bad.getvalue())

    def test_a_git_failure_is_reported_not_read_as_an_empty_history(self):
        from unittest import mock

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            (root / "a.py").write_text("x = 1\n", encoding="utf-8")
            refused = subprocess.CompletedProcess([], 128, "", "fatal: detected dubious ownership in repository\n")
            with mock.patch("meet_your_code.why.subprocess.run", return_value=refused):
                got = build(root)
        self.assertEqual(got["git_error"], "fatal: detected dubious ownership in repository")
        self.assertIn("could not read this project's git history", got["vibe_summary"])
        self.assertNotIn("Writing commit messages", got["vibe_summary"])

    def test_missing_path_raises_plan_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PlanError):
                build(Path(tmp, "no-such-path"))


if __name__ == "__main__":
    unittest.main()
