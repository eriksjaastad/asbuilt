import contextlib
import fcntl
import io
import os
import subprocess
import sys
import threading
import time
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

    def server_port(self, earlier=None, exits=None, kill=None):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(repo, "init", "-q")
        child = mock.Mock(pid=4242, returncode=exits)
        child.poll.return_value = exits
        with (
            mock.patch.object(lessons, "_earlier", return_value=earlier),
            mock.patch.object(lessons.os, "kill", side_effect=kill) as kill,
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

    def test_an_earlier_server_that_already_stopped_is_not_an_error(self):
        port, kill, start, state = self.server_port(earlier=(9001, 77), kill=ProcessLookupError)
        self.assertEqual([port, state], [9001, "9001 4242"])

    def test_while_another_hook_restarts_the_server_its_port_is_used(self):
        repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        git(repo, "init", "-q")
        (repo / ".git" / "meet-your-code-lessons.server").write_text("9007 1")
        with (
            open(repo / ".git" / "meet-your-code-lessons.lock", "w") as held,
            mock.patch.object(lessons, "_serving", return_value=True),
            mock.patch.object(lessons, "_start") as start,
        ):
            fcntl.flock(held, fcntl.LOCK_EX)  # the other hook, mid-restart
            release = threading.Timer(0.5, fcntl.flock, (held, fcntl.LOCK_UN))
            release.start()
            self.assertEqual(lessons._server_port(repo, 8765, wait=5), 9007)
            release.join()
        start.assert_not_called()


GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
COMMIT = ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q"]


def head(cwd):
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=cwd, capture_output=True, text=True).stdout.strip()


class EarlierServerTest(unittest.TestCase):
    """`_earlier` against real processes: it must know our server and nothing else."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "my repo"
        self.state = self.root.parent / "state"
        # A stand-in whose command line carries the server's arguments, without serving anything.
        argv = lessons._argv(self.root, 8799)
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", *argv[1:]])
        self.addCleanup(self.child.wait)
        self.addCleanup(self.child.kill)

    def test_it_finds_our_server_and_only_ours(self):
        self.state.write_text(f"8799 {self.child.pid}")
        self.assertEqual(lessons._earlier(self.state, self.root), (8799, self.child.pid))
        self.assertIsNone(lessons._earlier(self.state, self.root.parent / "other"))
        self.state.write_text(f"8798 {self.child.pid}")
        self.assertIsNone(lessons._earlier(self.state, self.root))
        dead = subprocess.Popen([sys.executable, "-c", ""])
        dead.wait()
        self.state.write_text(f"8799 {dead.pid}")
        self.assertIsNone(lessons._earlier(self.state, self.root))
        self.state.write_text("not a record")
        self.assertIsNone(lessons._earlier(self.state, self.root))

    def test_the_server_start_uses_the_command_line_it_is_known_by(self):
        with mock.patch.object(lessons.subprocess, "Popen") as popen:
            lessons._start(self.root, 8799, None)
        self.assertEqual(popen.call_args.args[0], lessons._argv(self.root, 8799))
        self.assertEqual(popen.call_args.args[0][1:], ["-m", "meet_your_code", str(self.root), "--port", "8799"])


class RealHookTest(unittest.TestCase):
    """The written hook, run by git on a real fast-forward merge, in a folder with a space in its name."""

    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ, {**GIT_ENV, "MEET_YOUR_CODE_OPEN": "print"}))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "a repo"
        self.repo.mkdir()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "app.py").write_text("def a():\n    return 1\n")
        git(self.repo, "add", "app.py")
        git(self.repo, *COMMIT, "-m", "one")
        self.log = self.repo / ".git" / "meet-your-code-lessons.log"
        # The real `lessons open`, with the server start stubbed so no port is held; slow on purpose.
        stub = (
            "import sys, time; from meet_your_code import lessons; "
            "lessons._server_port = lambda root: (time.sleep(3), 9123)[1]; "
            "sys.exit(lessons.main(sys.argv[2:]))"
        )
        with mock.patch.object(lessons, "command", return_value=[sys.executable, "-c", stub]):
            self.assertEqual(quiet(lessons.turn_on, self.repo)[0], 0)

    def test_a_merge_opens_the_range_without_waiting_for_the_server(self):
        start = head(self.repo)
        git(self.repo, "checkout", "-q", "-b", "work")
        (self.repo / "app.py").write_text("def a():\n    return 2\n")
        git(self.repo, *COMMIT, "-am", "two")
        end = head(self.repo)
        git(self.repo, "checkout", "-q", "main")
        began = time.monotonic()
        git(self.repo, "merge", "-q", "--ff-only", "work")
        self.assertLess(time.monotonic() - began, 2.5)  # the 3 s server start runs in the background
        deadline = time.monotonic() + 20
        while "http" not in (self.log.read_text() if self.log.exists() else ""):
            self.assertLess(time.monotonic(), deadline, "the hook never logged a URL")
            time.sleep(0.1)
        self.assertEqual(self.log.read_text(), f"http://127.0.0.1:9123/?from={start}&to={end}\n")

    def test_no_change_opens_nothing(self):
        git(self.repo, "update-ref", "ORIG_HEAD", "HEAD")
        hook = self.repo / ".git" / "hooks" / "post-merge"
        subprocess.run([str(hook), "0"], cwd=self.repo, check=True, timeout=10)
        time.sleep(0.5)
        self.assertFalse(self.log.exists())

    def test_a_worktree_shares_the_repositorys_hook(self):
        tree = self.repo.parent / "the tree"
        git(self.repo, "worktree", "add", "-q", "-b", "wt", str(tree))
        self.assertEqual(lessons.hook_path(tree), self.repo / ".git" / "hooks" / "post-merge")


if __name__ == "__main__":
    unittest.main()
