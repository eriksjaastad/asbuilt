import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code import lessons
from meet_your_code.cli import main

A, B = "a" * 40, "b" * 40


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def quiet(call, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
        return call(*args), err.getvalue()


class LessonsHookTest(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        # This machine's own git config (a global core.hooksPath, say) stays out of the tests.
        self.config = Path(self.enterContext(tempfile.TemporaryDirectory())) / "gitconfig"
        self.config.write_text("")
        self.enterContext(
            mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(self.config), "GIT_CONFIG_NOSYSTEM": "1"})
        )
        git(self.repo, "init", "-q")
        self.hook = self.repo / ".git" / "hooks" / "post-merge"

    def test_on_writes_an_executable_marked_hook_and_off_removes_it(self):
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        text = self.hook.read_text()
        self.assertTrue(text.startswith("#!/bin/sh\n"))
        self.assertIn(lessons.MARKER, text)
        self.assertIn(' lessons open "$(git rev-parse --show-toplevel)" "$from" "$to"', text)
        self.assertTrue(os.access(self.hook, os.X_OK))
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 0)
        self.assertFalse(self.hook.exists())
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 0)  # already off is fine

    def test_a_second_on_rewrites_our_own_hook(self):
        quiet(lessons.turn_on, self.repo)
        first = self.hook.read_text()
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)
        self.assertEqual(self.hook.read_text(), first)

    def test_a_hook_someone_else_wrote_is_never_replaced_or_removed(self):
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.write_text("#!/bin/sh\necho theirs\n")
        code, err = quiet(lessons.turn_on, self.repo)
        self.assertEqual(code, 1)
        self.assertIn("was not written by Meet Your Code", err)
        self.assertIn("lessons open", err)  # says what line to add
        code, err = quiet(lessons.turn_off, self.repo)
        self.assertEqual(code, 1)
        self.assertIn("left alone", err)
        self.assertEqual(self.hook.read_text(), "#!/bin/sh\necho theirs\n")

    def test_a_linked_hook_is_foreign_and_its_target_is_untouched(self):
        target = self.repo / "shared-post-merge"
        target.write_text(f"#!/bin/sh\n{lessons.MARKER}\n")
        self.hook.parent.mkdir(parents=True, exist_ok=True)
        self.hook.symlink_to(target)
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 1)
        self.assertEqual(quiet(lessons.turn_off, self.repo)[0], 1)
        self.assertTrue(self.hook.is_symlink())
        self.assertEqual(target.read_text(), f"#!/bin/sh\n{lessons.MARKER}\n")

    def test_core_hooks_path_is_honoured(self):
        git(self.repo, "config", "core.hooksPath", "githooks")
        quiet(lessons.turn_on, self.repo)
        self.assertTrue((self.repo / "githooks" / "post-merge").exists())
        self.assertFalse(self.hook.exists())

    def test_a_global_hooks_path_is_never_written_and_is_named(self):
        shared = self.repo / "shared-hooks"
        self.config.write_text(f"[core]\n\thooksPath = {shared}\n")
        code, err = quiet(lessons.turn_on, self.repo)
        self.assertEqual(code, 1)  # git would run the shared hook, not ours: not on yet
        self.assertTrue(self.hook.exists())
        self.assertFalse(shared.exists())
        self.assertIn(f"core.hooksPath to {shared}", err)
        shared.mkdir()
        (shared / "post-merge").write_text('#!/bin/sh\nhook="$(git rev-parse --git-common-dir)/hooks/post-merge"\n')
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 1)  # naming the path is not running it
        (shared / "post-merge").write_text(f"#!/bin/sh\n{lessons.DISPATCH}\n")
        self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)  # the shared hook runs ours now

    def test_outside_a_repository_it_says_so(self):
        outside = Path(self.enterContext(tempfile.TemporaryDirectory()))
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(outside.parent)}):
            code, err = quiet(lessons.turn_on, outside)
        self.assertEqual(code, 1)
        self.assertIn("inside a git repository", err)

    def test_the_cli_routes_lessons_and_keeps_plan_paths(self):
        with contextlib.chdir(self.repo):
            self.assertEqual(quiet(main, ["lessons", "on"])[0], 0)
            self.assertTrue(self.hook.exists())
            self.assertEqual(quiet(main, ["lessons", "off"])[0], 0)
        with mock.patch("meet_your_code.cli._serve_overview", return_value=0) as served:
            main([str(self.repo)])
        served.assert_called_once()


class LessonUrlTest(unittest.TestCase):
    def test_the_url_carries_the_merge_range(self):
        self.assertEqual(lessons.lesson_url(8765, A, B), f"http://127.0.0.1:8765/?from={A}&to={B}")

    def test_only_commit_ids_go_into_the_url(self):
        for bad in ("HEAD", "a" * 39, A + "&x=1", "$(touch x)"):
            with self.assertRaises(ValueError):
                lessons.lesson_url(8765, bad, B)

    def test_open_lesson_hands_the_range_url_to_the_opener(self):
        opened = []
        with mock.patch.object(lessons, "_server_port", return_value=9000):
            self.assertEqual(lessons.open_lesson("/repo", A, B, opener=opened.append), 0)
        self.assertEqual(opened, [f"http://127.0.0.1:9000/?from={A}&to={B}"])

    def test_print_mode_prints_instead_of_opening(self):
        with (
            mock.patch.dict(os.environ, {"MEET_YOUR_CODE_OPEN": "print"}),
            mock.patch.object(lessons.webbrowser, "open") as browser,
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            lessons._open_browser("http://127.0.0.1:1/")
        browser.assert_not_called()
        self.assertEqual(out.getvalue(), "http://127.0.0.1:1/\n")

    def test_a_browser_that_cannot_open_is_reported(self):
        with (
            mock.patch.dict(os.environ, {"MEET_YOUR_CODE_OPEN": ""}),
            mock.patch.object(lessons.webbrowser, "open", return_value=False),
            mock.patch.object(lessons, "_server_port", return_value=9000),
        ):
            code, err = quiet(lessons.open_lesson, "/repo", A, B)
        self.assertEqual(code, 1)
        self.assertIn(f"no browser could be opened; the lesson is at http://127.0.0.1:9000/?from={A}", err)

    def server_port(self, earlier=None, exits=None):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(repo, "init", "-q")
        child = mock.Mock(pid=4242, returncode=exits)
        child.poll.return_value = exits
        with (
            mock.patch.object(lessons, "_earlier", return_value=earlier),
            mock.patch.object(lessons.os, "kill") as kill,
            mock.patch.object(lessons, "_free", return_value=True),
            mock.patch.object(lessons, "_start", return_value=child) as start,
            mock.patch.object(lessons, "_serving", return_value=True),
        ):
            port = lessons._server_port(repo, 8765)
        state = (repo / ".git" / "meet-your-code-lessons.server").read_text()
        return port, kill, start, state

    def test_an_earlier_lessons_server_is_restarted_on_its_port_so_the_overview_is_new(self):
        port, kill, start, state = self.server_port(earlier=(9001, 77))
        self.assertEqual(port, 9001)
        kill.assert_called_once_with(77, lessons.signal.SIGTERM)
        self.assertEqual(start.call_args.args[1], 9001)
        self.assertEqual(state, "9001 4242")

    def test_with_no_earlier_server_one_starts_on_the_default_port(self):
        port, kill, start, state = self.server_port()
        self.assertEqual(port, 8765)
        kill.assert_not_called()
        self.assertEqual(state, "8765 4242")

    def test_a_server_that_fails_to_start_is_reported_at_once(self):
        with self.assertRaisesRegex(OSError, r"stopped \(exit 2\); see .*meet-your-code-lessons-server.log"):
            self.server_port(exits=2)

if __name__ == "__main__":
    unittest.main()
