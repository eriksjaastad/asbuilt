"""Command-line entry point for `meet-your-code`: serve a live plan chart or a folder's component overview."""

import argparse
import contextlib
import errno
import sys
import threading
import traceback
import webbrowser
from pathlib import Path

from meet_your_code import changes, lessons, overview, plan
from meet_your_code.hub import Hub
from meet_your_code.server import OverviewServer, Server
from meet_your_code.state import PlanError, build
from meet_your_code.watch import snapshot, watch

USAGE = """\
Open the address it prints. Saving the file redraws the page. If the file is
missing or cannot be drawn, the page says why, and the chart comes back when
the file is fixed. Stop with Ctrl-C.

`meet-your-code lessons on`, run in a git repository, opens its overview by
itself after every merge there (git pull included); `lessons off` stops it.

The plan is ELK JSON (eclipse.org/elk, "JSON format"): boxes inside boxes, and
arrows between them. A box shows its first label; a second label, if any, is
drawn under it in smaller type, for a short note on what the box does. Point
each arrow the way the work goes, from the step that runs first to the one
after it: the chart reads top to bottom along the arrows, and it is never wider
than a laptop screen (1440 px): a plan too wide for that grows downward. An
arrow's label is drawn beside it, for what starts that step (a schedule, a click on a link).
For example:

  {"id": "root",
   "children": [
     {"id": "read_plan", "labels": [{"text": "read_plan()"},
                                    {"text": "reads the plan file"}]},
     {"id": "draw_chart", "labels": [{"text": "draw_chart()"}]}],
   "edges": [{"id": "e1", "sources": ["read_plan"], "targets": ["draw_chart"],
              "labels": [{"text": "on each save"}]}]}
"""


def _report_bind_error(port, exc):
    """Print why the localhost HTTP server could not bind to `port` and return exit code 2."""
    why = exc
    # Taken is usually the default port, which whoever started meet-your-code never chose: say what to do.
    if getattr(exc, "errno", None) == errno.EADDRINUSE:
        why = "it is in use, perhaps by meet-your-code already running. "
        why += "Stop that one, or choose another port with --port N."
    print(f"meet-your-code: cannot start on 127.0.0.1:{port}: {why}", file=sys.stderr)
    return 2


def _show(url, open_it):
    """Open the page in the person's browser when they asked for it with --open; never by default."""
    if open_it:
        webbrowser.open(url)


def _serve_overview(project_dir, port, open_it=False):
    """Serve the folder's overview at the printed address, as a plan is served, until interrupted."""
    # Where the overview is drawn from, taken first: a merge's parts are named only when that is the merge (#9326).
    try:
        git = changes.snapshot(project_dir)
    except PlanError as exc:
        print(f"meet-your-code: cannot read git here, so a merge's changes will not be shown: {exc}", file=sys.stderr)
        git = {"error": str(exc)}
    try:
        payload = overview.build(project_dir)
    except (PlanError, OSError) as exc:
        print(f"meet-your-code: {exc}", file=sys.stderr)
        return 2
    for line in overview.problems(payload):
        print(f"meet-your-code: {line}", file=sys.stderr)
    try:
        server = OverviewServer(port, payload, git=git)
    except (OSError, OverflowError) as exc:
        return _report_bind_error(port, exc)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"meet-your-code: showing {project_dir} at {url}", flush=True)
    _show(url, open_it)
    with server, contextlib.suppress(KeyboardInterrupt):
        server.serve_forever()
    return 0


DEFAULT_PLAN = Path("meet-your-code/plan.json")
OLD_DEFAULT_PLAN = Path("asbuilt/plan.json")  # the default before the rename, still read when it is the only one


def main(argv=None):
    """Serve the plan file as a chart on this machine, redrawn when it is saved, or a folder's overview, until interrupted."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["lessons"]:  # a plan or folder named lessons is still reachable as ./lessons
        return lessons.main(argv[1:])
    parser = argparse.ArgumentParser(
        "meet-your-code",
        description="Draw a plan file as a chart in the browser, or open the component overview of a project folder, on this machine only.",
        epilog=USAGE,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "plan",
        nargs="?",
        type=Path,
        default=DEFAULT_PLAN,
        help="a plan file, or a project folder for its component overview (default %(default)s)",
    )
    parser.add_argument("--port", type=int, default=8765, help="default %(default)s")
    parser.add_argument("--open", action="store_true", help="also open the page in your browser")
    args = parser.parse_args(argv)
    if args.plan == DEFAULT_PLAN and not DEFAULT_PLAN.exists() and OLD_DEFAULT_PLAN.exists():
        args.plan = OLD_DEFAULT_PLAN  # a plan saved before the rename (D-029)
    if args.plan.is_dir():
        return _serve_overview(args.plan, args.port, args.open)
    # The page is drawn from the snapshot the watch settled on, never from a reread.
    shown = [snapshot(args.plan)]
    hub = Hub(lambda: build(lambda: plan.parse_snapshot(shown[0], args.plan.name)))
    try:
        server = Server(args.port, hub)
    except (OSError, OverflowError) as exc:  # in use, no permission, out of range
        return _report_bind_error(args.port, exc)
    stop, failed = threading.Event(), []

    def changed(now):
        shown[0] = now
        hub.refresh()

    def watching():
        try:
            watch(args.plan, changed, stop, shown[0])
        except Exception as exc:  # a dead watch ends the command, not a stale page
            failed.append(exc)
            server.shutdown()

    threading.Thread(target=watching, daemon=True).start()
    # flush: piped or captured output is block-buffered, and the address must show before serving starts.
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"meet-your-code: drawing {args.plan} at {url}", flush=True)
    _show(url, args.open)
    with server, contextlib.suppress(KeyboardInterrupt):  # leaving closes the socket
        server.serve_forever()
    stop.set()
    if failed:
        print(f"meet-your-code: stopped, the watch of {args.plan} failed:", file=sys.stderr)
        traceback.print_exception(failed[0])
        return 1
    return 0
