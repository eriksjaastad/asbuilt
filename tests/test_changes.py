"""What one merge changed (#9326): git's files mapped onto the overview's own components."""

import http.client
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code import changes, overview
from meet_your_code.server import OverviewServer
from meet_your_code.state import PlanError

GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def commit(cwd, message):
    git(cwd, "add", "-A")
    git(cwd, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", message)
    return git(cwd, "rev-parse", "HEAD")


class MergeCase(unittest.TestCase):
    """A project with two commands and a shared helper, then one commit that changes some of it."""

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, GIT_ENV))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git(self.root, "init", "-q")
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "demo"\n[project.scripts]\nalpha = "alpha:main"\nbeta = "beta:main"\n'
        )
        (self.root / "helpers.py").write_text("def shared():\n    return 1\n")
        (self.root / "alpha.py").write_text("from helpers import shared\n\ndef main():\n    return shared()\n")
        (self.root / "beta.py").write_text("from helpers import shared\n\ndef main():\n    return shared() + 1\n")
        (self.root / "old.py").write_text("def gone():\n    return 0\n")
        (self.root / "README.md").write_text("demo\n")
        self.start = commit(self.root, "first")
        (self.root / "alpha.py").write_text("from helpers import shared\n\ndef main():\n    return shared() * 2\n")
        (self.root / "old.py").unlink()  # governance: allow-delete DS001: a file in this test's own temporary repository, deleted to test a deletion
        (self.root / "README.md").write_text("demo, now doubled\n")
        self.end = commit(self.root, "feat: Double alpha")
        self.payload = overview.build(self.root)


class ChangesTest(MergeCase):
    def test_the_changed_component_is_named_and_the_unchanged_ones_are_not(self):
        found = changes.changes(self.root, self.payload, self.start, self.end)
        self.assertEqual(found["commits"], ["feat: Double alpha"])
        self.assertEqual(found["commit_count"], 1)
        self.assertTrue(found["at_head"])
        names = [(p["kind"], p["language"], p["name"], p["files"]) for p in found["parts"]]
        self.assertEqual(names, [("component", "python", "alpha", ["alpha.py"])])

    def test_a_changed_file_in_no_part_and_a_deleted_file_are_named_as_such(self):
        found = changes.changes(self.root, self.payload, self.start, self.end)
        self.assertEqual(found["outside"], ["README.md"])
        self.assertEqual(found["deleted"], ["old.py"])

    def test_a_changed_shared_helper_is_its_own_part(self):
        (self.root / "helpers.py").write_text("def shared():\n    return 2\n")
        later = commit(self.root, "fix: Share two")
        found = changes.changes(self.root, overview.build(self.root), self.end, later)
        parts = {(p["kind"], p["name"]) for p in found["parts"]}
        self.assertIn(("shared", "helpers.py"), parts)
        self.assertNotIn(("component", "beta"), parts)

    def test_an_older_range_says_the_overview_is_drawn_from_now(self):
        found = changes.changes(self.root, self.payload, self.start, self.start)
        self.assertFalse(found["at_head"])
        self.assertEqual((found["parts"], found["commits"]), ([], []))

    def test_anything_but_two_full_commit_ids_is_refused_before_git_runs(self):
        bad = ["HEAD", self.end[:12], "--output=/tmp/x", self.end.upper(), "", f"{self.end}\n", None]
        with mock.patch.object(changes.subprocess, "run") as run:
            for value in bad:
                with self.subTest(value=value), self.assertRaisesRegex(PlanError, "not a full commit id"):
                    changes.changes(self.root, self.payload, self.start, value)
        run.assert_not_called()

    def test_a_commit_git_does_not_have_is_an_error_not_an_empty_answer(self):
        with self.assertRaisesRegex(PlanError, "git diff failed"):
            changes.changes(self.root, self.payload, self.start, "f" * 40)

    def test_a_hook_exported_git_dir_does_not_point_git_elsewhere(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": str(Path(tempfile.gettempdir()) / "nowhere.git")}):
            found = changes.changes(self.root, self.payload, self.start, self.end)
        self.assertEqual(found["deleted"], ["old.py"])

    def test_a_folder_outside_git_has_no_root(self):
        with tempfile.TemporaryDirectory() as outside:
            with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(Path(outside).parent)}):
                self.assertIsNone(changes.project_root(outside))
        self.assertEqual(changes.project_root(self.root), self.root)
        self.assertIsNone(changes.project_root(self.root / "alpha.py"))


class ChangesServerTest(MergeCase):
    def serve(self, git_root):
        try:
            server = OverviewServer(0, self.payload, git_root=git_root)
        except PermissionError:
            self.skipTest("sandbox blocks loopback sockets")
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def get(self, server, path):
        conn = http.client.HTTPConnection(*server.server_address, timeout=10)
        self.addCleanup(conn.close)
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()

    def test_changes_json_answers_for_the_range_in_the_query(self):
        server = self.serve(self.root)
        status, body = self.get(server, f"/changes.json?from={self.start}&to={self.end}")
        self.assertEqual(status, 200)
        found = json.loads(body)
        self.assertEqual([p["name"] for p in found["parts"]], ["alpha"])
        self.assertEqual(found["deleted"], ["old.py"])

    def test_a_bad_range_is_a_400_with_the_reason(self):
        server = self.serve(self.root)
        for query in (f"from={self.start}", f"from={self.start}&to=main", "from=;ls&to=x"):
            with self.subTest(query=query):
                status, body = self.get(server, f"/changes.json?{query}")
                self.assertEqual(status, 400)
                self.assertIn("not a full commit id", json.loads(body)["error"])

    def test_without_git_there_is_no_changes_json(self):
        server = self.serve(None)
        status, _ = self.get(server, f"/changes.json?from={self.start}&to={self.end}")
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
