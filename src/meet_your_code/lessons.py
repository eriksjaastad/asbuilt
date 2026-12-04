"""`meet-your-code lessons on|off`: a git post-merge hook that opens the project's overview after each merge (D-036)."""

import argparse
import contextlib
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

from meet_your_code import packages
from meet_your_code.state import PlanError

MARKER = "# meet-your-code lessons hook: `meet-your-code lessons off` removes it"
PORT = 8765
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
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
    done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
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
    return None if hooks is None else (Path(cwd) / hooks / "post-merge").resolve()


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
    if path.exists() and MARKER not in path.read_text(errors="replace"):
        return _fail(
            f"{path} already exists and was not written by Meet Your Code, so it was left alone.\n"
            "To have lessons too, add this line to it:\n"
            f'  {line} lessons open "$(git rev-parse --show-toplevel)" "$(git rev-parse ORIG_HEAD)" "$(git rev-parse HEAD)" &'
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HOOK.format(marker=MARKER, command=line))
    path.chmod(0o755)
    print(f"meet-your-code: lessons on. After each merge here the overview opens. Hook: {path}")
    shared = _shared_hooks(cwd)
    if shared:
        print(
            f"meet-your-code: but your git config sets core.hooksPath to {shared} for every repository, so git runs\n"
            f"{shared}/post-merge instead of this hook. Lessons open only if that hook also runs this one, e.g.:\n"
            '  hook="$(git rev-parse --git-common-dir)/hooks/post-merge"; [ -x "$hook" ] && "$hook" "$@"'
        )
    return 0


def turn_off(cwd="."):
    """Remove our post-merge hook; a hook someone else wrote is left in place and named."""
    path = hook_path(cwd)
    if path is None:
        return _fail("lessons off runs inside a git repository.")
    if not path.exists():
        print("meet-your-code: lessons were already off.")
        return 0
    if MARKER not in path.read_text(errors="replace"):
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
    """The project name the Meet Your Code overview on `port` serves, or None when nothing answers as one."""
    try:
        with urlopen(f"http://127.0.0.1:{port}/overview.json", timeout=2) as answer:
            return json.load(answer).get("project")
    except (OSError, ValueError, AttributeError):  # governance: allow-silent SF002: no answer as an overview means no server of ours on that port
        return None


def _free(port):
    """Whether `port` on 127.0.0.1 can be bound now."""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:  # governance: allow-silent SF002: a port that cannot be bound is the answer, not a failure
            return False
        return True


def _start(root, port):
    """Start `meet-your-code ROOT --port PORT` detached, so it outlives the hook."""
    subprocess.Popen(
        [sys.executable, "-m", "meet_your_code", str(root), "--port", str(port)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _server_port(root, port=PORT, wait=60):
    """A port serving `root`'s overview: a running server for this project, else one started detached."""
    project = packages.find(root)["project"]
    git_dir = _git(root, "rev-parse", "--absolute-git-dir")
    remembered = Path(git_dir or root) / "meet-your-code-lessons.port"  # the port a busy default sent us to
    with contextlib.suppress(OSError, ValueError):
        known = int(remembered.read_text())
        if _serving(known) == project:
            return known
    if _serving(port) == project:
        return port
    if not _free(port):  # taken by another project or program: use any free port
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
    if git_dir:
        remembered.write_text(str(port))
    _start(root, port)
    deadline = time.monotonic() + wait
    while _serving(port) is None:
        if time.monotonic() > deadline:
            raise OSError(f"the overview server for {root} did not answer on port {port}")
        time.sleep(0.2)
    return port


def _open_browser(url):
    """Open the lesson in the browser; MEET_YOUR_CODE_OPEN=print prints the address instead (tests, checks)."""
    if os.environ.get("MEET_YOUR_CODE_OPEN") == "print":
        print(url, flush=True)
    else:
        webbrowser.open(url)


def open_lesson(root, start, end, opener=_open_browser):
    """Serve `root`'s overview (reusing a running server) and open it on the merge range start..end."""
    try:
        url = lesson_url(_server_port(Path(root)), start, end)
    except (OSError, ValueError, PlanError) as exc:
        return _fail(str(exc))
    opener(url)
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
    if args.action == "on":
        return turn_on()
    if args.action == "off":
        return turn_off()
    return open_lesson(args.root, args.start, args.end)
