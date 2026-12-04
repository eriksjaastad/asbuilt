"""What one merge changed (#9326): git's files mapped onto the overview's own components."""

import contextlib
import http.client
import io
import json
import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code import changes, cli, overview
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
    """Python and JavaScript, each with two components and a shared helper; then one commit changing
    one component and the shared helper in each language, a file in no part, and deleting one."""

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, GIT_ENV))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git(self.root, "init", "-q")
        files = {
            "pyproject.toml": '[project]\nname = "demo"\n[project.scripts]\nalpha = "alpha:main"\nbeta = "beta:main"\n',
            "helpers.py": "def shared():\n    return 1\n",
            "alpha.py": "from helpers import shared\n\ndef main():\n    return shared()\n",
            "beta.py": "from helpers import shared\n\ndef main():\n    return shared() + 1\n",
            "h.js": "export function h() {\n  return 1;\n}\n",
            "one.js": 'import { h } from "./h.js";\nfunction go() {\n  return h();\n}\ngo();\n',
            "two.js": 'import { h } from "./h.js";\nfunction run() {\n  return h() + 1;\n}\nrun();\n',
            "old.py": "def gone():\n    return 0\n",
            "README.md": "demo\n",
        }
        for name, text in files.items():
            (self.root / name).write_text(text)
        self.start = commit(self.root, "first")
        (self.root / "alpha.py").write_text("from helpers import shared\n\ndef main():\n    return shared() * 2\n")
        (self.root / "helpers.py").write_text("def shared():\n    return 2\n")
        (self.root / "one.js").write_text('import { h } from "./h.js";\nfunction go() {\n  return h() * 2;\n}\ngo();\n')
        (self.root / "h.js").write_text("export function h() {\n  return 2;\n}\n")
        (self.root / "old.py").unlink()  # governance: allow-delete DS001: a file in this test's own temporary repository, deleted to test a deletion
        (self.root / "README.md").write_text("demo, now doubled\n")
        self.end = commit(self.root, "feat: Double everything")
        self.snap = changes.snapshot(self.root)
        self.payload = overview.build(self.root)


class ChangesTest(MergeCase):
    def test_every_changed_part_in_both_languages_is_named_and_no_unchanged_one(self):
        found = changes.changes(self.snap, self.payload, self.start, self.end)
        self.assertEqual(found["drawn"], "match")
        self.assertEqual((found["commits"], found["commit_count"]), (["feat: Double everything"], 1))
        named = [(p["kind"], p["language"], p["name"], p["files"]) for p in found["parts"]]
        self.assertEqual(named, [
            ("component", "python", "alpha", ["alpha.py"]),
            ("shared", "python", "helpers.py", ["helpers.py"]),
            ("component", "javascript", "go", ["one.js"]),
            ("shared", "javascript", "h.js", ["h.js"]),
        ])
        every = {(p["language"], p["name"]) for p in changes.parts(self.payload)}
        self.assertEqual(every - {(p["language"], p["name"]) for p in found["parts"]}, {("python", "beta"), ("javascript", "two")})

    def test_a_changed_file_in_no_part_and_a_deleted_file_are_named_as_such(self):
        found = changes.changes(self.snap, self.payload, self.start, self.end)
        self.assertEqual(found["outside"], ["README.md"])
        self.assertEqual(found["deleted"], ["old.py"])

    def test_an_overview_drawn_from_another_commit_names_no_parts(self):
        found = changes.changes(self.snap, self.payload, self.end, self.start)  # a range ending elsewhere
        self.assertEqual(found["drawn"], "other_commit")
        self.assertEqual(found["parts"], [])
        self.assertIn("alpha.py", found["outside"])

    def test_an_overview_drawn_with_uncommitted_edits_or_new_files_names_no_parts(self):
        for make in (lambda: (self.root / "beta.py").write_text("def main():\n    return 9\n"),
                     lambda: (self.root / "new.py").write_text("x = 1\n")):
            with self.subTest(make=make):
                make()
                snap = changes.snapshot(self.root)
                self.assertTrue(snap["dirty"])
                found = changes.changes(snap, self.payload, self.start, self.end)
                self.assertEqual((found["drawn"], found["parts"]), ("uncommitted", []))
                self.assertEqual(found["outside"], ["README.md", "alpha.py", "h.js", "helpers.py", "one.js"])
                git(self.root, "checkout", "-q", "--", ".")
                git(self.root, "clean", "-qfd")

    def test_uncommitted_notes_or_media_leave_the_parts_named(self):
        (self.root / "README.md").write_text("edited, not committed\n")
        (self.root / "talk.mp4").write_bytes(b"\0")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_x.py").write_text("def test_x():\n    pass\n")  # the overview skips tests
        (self.root / "one.test.js").write_text("go();\n")
        snap = changes.snapshot(self.root)
        self.assertEqual(snap["dirty"], ["README.md", "one.test.js", "talk.mp4", "tests/test_x.py"])
        found = changes.changes(snap, self.payload, self.start, self.end)
        self.assertEqual((found["drawn"], len(found["parts"])), ("match", 4))

    def test_each_language_skips_only_its_own_reader_folders(self):
        (self.root / "vendor").mkdir()
        (self.root / "vendor" / "lib.js").write_text("export const x = 1;\n")  # the JS reader skips vendor/
        found = changes.changes(changes.snapshot(self.root), self.payload, self.start, self.end)
        self.assertEqual(found["drawn"], "match")
        (self.root / "vendor" / "a.py").write_text("def f():\n    return 1\n")  # the Python reader charts it
        found = changes.changes(changes.snapshot(self.root), self.payload, self.start, self.end)
        self.assertEqual((found["drawn"], found["parts"]), ("uncommitted", []))

    def test_a_symlinked_js_file_is_not_charted_wherever_the_server_runs(self):
        target = Path(self.enterContext(tempfile.TemporaryDirectory())) / "real.js"
        target.write_text("export const x = 1;\n")
        (self.root / "sym.js").symlink_to(target)  # the JS reader does not follow symlinked files
        self.assertFalse(changes._readable(self.root, "sym.js"))
        self.assertTrue(changes._readable(self.root, "plain.js"))
        found = changes.changes(changes.snapshot(self.root), self.payload, self.start, self.end)
        self.assertEqual((found["drawn"], len(found["parts"])), ("match", 4))

    def test_a_subfolder_names_its_uncommitted_paths_from_itself(self):
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "m.py").write_text("def f():\n    return 1\n")
        (self.root / "loose.py").write_text("x = 1\n")
        self.assertEqual(changes.snapshot(self.root / "pkg")["dirty"], ["m.py"])

    def test_anything_but_two_full_commit_ids_is_refused_before_git_runs(self):
        bad = ["HEAD", self.end[:12], "--output=/tmp/x", self.end.upper(), "", f"{self.end}\n", None]
        with mock.patch.object(changes.subprocess, "run") as run:
            for value in bad:
                with self.subTest(value=value), self.assertRaisesRegex(PlanError, "not a full commit id"):
                    changes.changes(self.snap, self.payload, self.start, value)
        run.assert_not_called()

    def test_a_commit_git_does_not_have_is_an_error_not_an_empty_answer(self):
        with self.assertRaisesRegex(PlanError, "git diff failed"):
            changes.changes(self.snap, self.payload, self.start, "f" * 40)

    def test_a_hook_exported_git_dir_does_not_point_git_elsewhere(self):
        with mock.patch.dict(os.environ, {"GIT_DIR": str(Path(tempfile.gettempdir()) / "nowhere.git")}):
            found = changes.changes(changes.snapshot(self.root), self.payload, self.start, self.end)
        self.assertEqual(found["deleted"], ["old.py"])

    def test_only_a_folder_git_says_is_outside_a_repository_has_no_snapshot(self):
        with tempfile.TemporaryDirectory() as outside:
            with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(Path(outside).parent)}):
                self.assertIsNone(changes.snapshot(outside))
        self.assertIsNone(changes.snapshot(self.root / "alpha.py"))
        self.assertEqual(self.snap, {"root": self.root, "head": self.end, "dirty": []})

    def test_a_broken_git_is_an_error_not_a_missing_repository(self):
        with mock.patch.dict(os.environ, {"PATH": ""}), self.assertRaisesRegex(PlanError, "git could not run"):
            changes.snapshot(self.root)
        with open(self.root / ".git" / "config", "a") as config:
            config.write("[broken\n")
        with self.assertRaisesRegex(PlanError, "git rev-parse failed"):
            changes.snapshot(self.root)

    def test_a_submodule_moved_to_another_commit_is_a_change_whatever_the_config_says(self):
        sub = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git(sub, "init", "-q")
        (sub / "x.txt").write_text("1\n")
        commit(sub, "one")
        git(self.root, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "lib")
        before = commit(self.root, "add lib")
        (sub / "x.txt").write_text("2\n")
        commit(sub, "two")
        git(self.root / "lib", "pull", "-q", "origin", "HEAD")
        after = commit(self.root, "move lib")
        for key in ("diff.ignoreSubmodules", "submodule.lib.ignore"):
            with self.subTest(key=key):
                git(self.root, "config", key, "all")
                found = changes.changes(changes.snapshot(self.root), self.payload, before, after)
                self.assertEqual(found["outside"], ["lib"])
                git(self.root, "config", "--unset", key)


class ChangesServerTest(MergeCase):
    def serve(self, snap):
        try:
            server = OverviewServer(0, self.payload, git=snap)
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
        server = self.serve(self.snap)
        status, body = self.get(server, f"/changes.json?from={self.start}&to={self.end}")
        self.assertEqual(status, 200)
        found = json.loads(body)
        self.assertEqual([p["name"] for p in found["parts"]], ["alpha", "helpers.py", "go", "h.js"])
        self.assertEqual(found["deleted"], ["old.py"])

    def test_a_bad_range_is_a_400_with_the_reason(self):
        server = self.serve(self.snap)
        for query in (f"from={self.start}", f"from={self.start}&to=main", "from=;ls&to=x"):
            with self.subTest(query=query):
                status, body = self.get(server, f"/changes.json?{query}")
                self.assertEqual(status, 400)
                self.assertIn("not a full commit id", json.loads(body)["error"])

    def test_without_git_there_is_no_changes_json_and_a_broken_git_says_why(self):
        status, _ = self.get(self.serve(None), f"/changes.json?from={self.start}&to={self.end}")
        self.assertEqual(status, 404)
        status, body = self.get(self.serve({"error": "git rev-parse failed: bad config"}), "/changes.json")
        self.assertEqual((status, json.loads(body)), (500, {"error": "git rev-parse failed: bad config"}))

    def test_the_command_says_when_git_cannot_be_read_and_still_serves_the_overview(self):
        err = io.StringIO()
        with (
            mock.patch.object(changes, "snapshot", side_effect=PlanError("git could not run: no git")),
            mock.patch.object(cli, "OverviewServer", side_effect=OSError("stop here")) as made,
            contextlib.redirect_stderr(err),
        ):
            cli._serve_overview(self.root, 0)
        self.assertIn("cannot read git here, so a merge's changes will not be shown: git could not run: no git", err.getvalue())
        self.assertEqual(made.call_args.kwargs["git"], {"error": "git could not run: no git"})


if __name__ == "__main__":
    unittest.main()
