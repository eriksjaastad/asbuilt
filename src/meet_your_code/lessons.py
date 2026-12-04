"""`meet-your-code lessons on|off`: a git post-merge hook that opens the project's overview after each merge (D-036)."""

import argparse
import contextlib
import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen


MARKER = "# meet-your-code lessons hook: `meet-your-code lessons off` removes it"
PORT = 8765
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# The line a shared post-merge hook needs to run this repository's own one; `on` looks for it as written.
DISPATCH = 'hook="$(git rev-parse --git-common-dir)/hooks/post-merge"; [ -x "$hook" ] && "$hook" "$@"'
HOOK = """\
#!/bin/sh
{marker}
# After a merge, open its lesson in the background so the merge is not slowed.
from=$(git rev-parse -q --verify ORIG_HEAD) || exit 0
to=$(git rev-parse -q --verify HEAD) || exit 0
[ "$from" = "$to" ] && exit 0
log="$(git rev-parse --git-dir)/meet-your-code-lessons.log"
{command} lessons open "$(git rev-parse --show-toplevel)" "$from" "$to" >"$log" 2>&1 </dev/null &
exit 0
"""


def _git(cwd, *args):
    """One git answer for the repository at `cwd`, or None outside a repository."""
    try:
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise OSError(f"git {' '.join(args)} did not answer in 20 s") from None
    return done.stdout.strip() if done.returncode == 0 else None


def _shared_hooks(cwd):
    """The hooks folder core.hooksPath names in the global or system git config, which every repository shares."""
    found = _git(cwd, "config", "--show-scope", "--get", "core.hooksPath")
    scope, _, path = (found or "").partition("\t")
    return path if scope in ("global", "system") else None


def hook_path(cwd="."):
    """This repository's own post-merge hook (worktrees and a repository's core.hooksPath honoured).
    A hooks folder set globally is shared by every repository, so ours goes in the repository's own."""
    if _shared_hooks(cwd):
        hooks = _git(cwd, "rev-parse", "--git-common-dir")
        hooks = hooks and str(Path(hooks) / "hooks")
    else:
        hooks = _git(cwd, "rev-parse", "--git-path", "hooks")
    return None if hooks is None else (Path(cwd) / hooks).resolve() / "post-merge"  # the hook itself is not followed


def command():
    """How the hook calls Meet Your Code: the installed command, else `uv run` from this source checkout."""
    installed = shutil.which("meet-your-code")
    if installed:
        return [str(Path(installed).absolute())]  # not resolved: a uv tool link survives upgrades
    source = Path(__file__).resolve().parents[2]
    uv = shutil.which("uv") or str(Path.home() / ".local/bin/uv")
    return [uv, "run", "--project", str(source), "meet-your-code"]


def turn_on(cwd="."):
    """Write our post-merge hook, replacing an earlier one of ours; never one written by someone else."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons on runs inside a git repository.")
    line = " ".join(shlex.quote(part) for part in command())
    if path.is_symlink() or path.exists() and MARKER not in path.read_text(errors="replace"):
        return _fail(
            f"{path} already exists and was not written by Meet Your Code, so it was left alone.\n"
            "To have lessons too, add this line to it:\n"
            f'  {line} lessons open "$(git rev-parse --show-toplevel)" "$(git rev-parse ORIG_HEAD)" "$(git rev-parse HEAD)" &'
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HOOK.format(marker=MARKER, command=line))
    path.chmod(0o755)
    shared = _shared_hooks(cwd)
    runner = Path(shared or ".").expanduser() / "post-merge"
    if shared and DISPATCH not in (runner.read_text(errors="replace") if runner.is_file() else ""):
        return _fail(
            f"wrote {path}, but your git config sets core.hooksPath to {shared} for every repository, so git runs\n"
            f"{runner} instead of this hook, and lessons will not open until that hook also runs this one:\n"
            '  ' + DISPATCH + "\n"
            "Then run `meet-your-code lessons on` again to check."
        )
    print(f"meet-your-code: lessons on. After each merge here the overview opens. Hook: {path}")
    return 0


def turn_off(cwd="."):
    """Remove our post-merge hook; a hook someone else wrote is left in place and named."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons off runs inside a git repository.")
    if not path.exists() and not path.is_symlink():
        print("meet-your-code: lessons were already off.")
        return 0
    if path.is_symlink() or MARKER not in path.read_text(errors="replace"):
        return _fail(f"{path} was not written by Meet Your Code, so it was left alone.")
    path.unlink()  # governance: allow-delete DS001: removes only a hook carrying our marker, which lessons on wrote and can rewrite
    print(f"meet-your-code: lessons off. Removed {path}")
    return 0


def lesson_url(port, start, end):
    """The overview address carrying the merge range; only full commit ids are accepted."""
    for sha in (start, end):
        if not SHA.fullmatch(sha):
            raise ValueError(f"not a commit id: {sha!r}")
    return f"http://127.0.0.1:{port}/?{urlencode({'from': start, 'to': end})}"


def _serving(port):
    """Whether a Meet Your Code overview answers on `port`."""
    try:
        with urlopen(f"http://127.0.0.1:{port}/overview.json", timeout=2) as answer:
            return isinstance(json.load(answer), dict)
    except (OSError, ValueError):  # governance: allow-silent SF002: no answer as an overview means nothing of ours is serving yet
        return False


def _free(port):
    """Whether the overview server could bind `port` on 127.0.0.1 now (as it does, past TIME_WAIT)."""
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:  # governance: allow-silent SF002: a port that cannot be bound is the answer, not a failure
            return False
        return True


def _earlier(state, root):
    """(port, pid) of the server an earlier lesson started for this checkout, if that process still serves it."""
    try:
        port, pid = (int(word) for word in state.read_text().split())
    except (OSError, ValueError):  # governance: allow-silent SF002: no readable record means no earlier server to stop
        return None
    try:
        running = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "command="], capture_output=True, text=True, timeout=10)
    except subprocess.TimeoutExpired:
        raise OSError("ps did not answer in 10 s") from None
    if running.returncode not in (0, 1) or running.stderr.strip():  # 1 with no output: no such process
        raise OSError(f"cannot tell whether process {pid} is the earlier lesson's server: {running.stderr.strip()}")
    return (port, pid) if " ".join(_argv(root, port)[1:]) in running.stdout else None


def _argv(root, port):
    """The overview server's command line; `_earlier` knows our server by it."""
    return [sys.executable, "-m", "meet_your_code", str(root), "--port", str(port)]


def _start(root, port, log):
    """Start `meet-your-code ROOT --port PORT` detached, so it outlives the hook; its errors go to `log`."""
    return subprocess.Popen(
        _argv(root, port),
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
    )


def _wait(ready, why, wait):
    deadline = time.monotonic() + wait
    while not ready():
        if time.monotonic() > deadline:
            raise OSError(why)
        time.sleep(0.2)


def _server_port(root, port=PORT, wait=60):
    """A port serving `root`'s overview as it is after the merge. The overview is drawn once when a
    server starts, so the server an earlier lesson started for this checkout is restarted on its port."""
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    if git_dir is None:
        raise OSError(f"{root} is not a git repository")
    state = Path(git_dir) / "meet-your-code-lessons.server"
    with open(Path(git_dir) / "meet-your-code-lessons.lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # another merge's hook is restarting the server: use the one it starts
            return _started_elsewhere(lock, state, wait)
        return _restart(root, port, wait, git_dir, state)


def _started_elsewhere(lock, state, wait):
    """The port of the server another hook is starting, once that hook lets go of the lock."""

    def done():
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:  # governance: allow-silent SF002: still held means the other hook is still starting it
            return False
        return True

    _wait(done, "another merge's hook is still starting the server", wait)
    port = int(state.read_text().split()[0])
    if not _serving(port):
        raise OSError(f"the server another merge's hook started does not answer on port {port}")
    return port


def _restart(root, port, wait, git_dir, state):
    """Stop the server an earlier lesson started for this checkout and start a fresh one on its port."""
    earlier = _earlier(state, root)
    if earlier:
        port = earlier[0]
        with contextlib.suppress(ProcessLookupError):  # it stopped by itself: nothing to stop
            os.kill(earlier[1], signal.SIGTERM)
        _wait(lambda: _free(port), f"port {port} was not let go by the earlier lesson's server", 10)
    elif not _free(port):  # taken by someone else's server or program: use any free port
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
    with open(Path(git_dir) / "meet-your-code-lessons-server.log", "w") as log:
        server = _start(root, port, log)
    state.write_text(f"{port} {server.pid}")

    def ready():
        if server.poll() is not None:
            raise OSError(f"the overview server for {root} stopped (exit {server.returncode}); see {log.name}")
        return _serving(port)

    _wait(ready, f"the overview server for {root} did not answer on port {port}", wait)
    return port


def _open_browser(url):
    """Open the lesson in the browser; MEET_YOUR_CODE_OPEN=print prints the address instead (tests, checks)."""
    if os.environ.get("MEET_YOUR_CODE_OPEN") == "print":
        print(url, flush=True)
    elif not webbrowser.open(url):
        raise OSError(f"no browser could be opened; the lesson is at {url}")


def open_lesson(root, start, end, opener=_open_browser):
    """Serve `root`'s overview on its port and open it on the merge range start..end."""
    try:
        url = lesson_url(_server_port(Path(root)), start, end)
        opener(url)
    except (OSError, ValueError) as exc:
        return _fail(str(exc))
    return 0


def _fail(message):
    print(f"meet-your-code: {message}", file=sys.stderr)
    return 1


def main(argv):
    """`meet-your-code lessons on|off` in a git repository; `open` is what the hook runs."""
    parser = argparse.ArgumentParser(
        "meet-your-code lessons",
        description="Open a lesson on the changes after every merge in this git repository (a post-merge hook).",
    )
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("on", help="install the post-merge hook in this repository")
    actions.add_parser("off", help="remove the hook, if Meet Your Code wrote it")
    shown = actions.add_parser("open", help="what the hook runs: serve ROOT and open the range FROM..TO")
    for name in ("root", "start", "end"):
        shown.add_argument(name)
    args = parser.parse_args(argv)
    try:
        if args.action == "on":
            return turn_on()
        if args.action == "off":
            return turn_off()
    except OSError as exc:
        return _fail(str(exc))
    return open_lesson(args.root, args.start, args.end)
