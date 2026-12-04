"""What one merge changed, from git and the overview alone (#9326, D-002, D-036).

`snapshot(folder)` records, when the overview is drawn, which commit the folder is at and
which of its paths have uncommitted changes. `changes(snap, payload, start, end)` asks git which files
changed between two commits and which commits are in the range, then names the components
and shared helper files the overview puts those files in. It does that only when the
overview was drawn from exactly `end` with no uncommitted change to code it charts; otherwise the files are
listed and the reason said, never placed in parts the code at `end` may not have.
A changed file in no part, and a deleted file, are named as such.

Known limit (accepted by Erik, 2026-12-04): the uncommitted-change check looks only at charted
files, manifests read and files a reader would chart. Three uncommitted inputs can still make
the parts wrong while it says "match": a path alias edited in tsconfig.json, a manifest edited
in a parent folder, and a git-ignored source file the overview read. The page says so.
"""

import os
import re
import subprocess
from pathlib import Path

from meet_your_code import built, javascript
from meet_your_code.state import PlanError

SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SECTIONS = (("python", "components"), ("javascript", "js_components"))
MAX_COMMITS = 50  # a merge of a long branch still lists the first ones; the rest are counted
GIT_SECONDS = 10
# A hook exports these for its own repository; the server it starts must find the repository from its folder.
HOOK_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR")


def _run(root, *args):
    """git's finished process in `root` (never a shell, time-limited, messages in English), or a PlanError."""
    env = {k: v for k, v in os.environ.items() if k not in HOOK_ENV}
    env["LC_ALL"] = "C"  # "not a git repository" is read below
    try:
        return subprocess.run(
            ["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace",
            timeout=GIT_SECONDS, env=env,
        )
    except subprocess.TimeoutExpired:
        raise PlanError(f"git {args[0]} did not answer in {GIT_SECONDS} s") from None
    except OSError as exc:
        raise PlanError(f"git could not run: {exc}") from None


def _git(root, *args):
    """git's output in `root`, or a PlanError saying why there is none."""
    done = _run(root, *args)
    if done.returncode != 0:
        raise PlanError(f"git {args[0]} failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return done.stdout


def snapshot(target):
    """{"root", "head", "dirty"} for a folder in a git work tree, as the overview is about to be drawn from it;
    None for a file or a folder git says is not in a repository. Any other git failure is a PlanError."""
    folder = Path(target)
    if not folder.is_dir():
        return None
    inside = _run(folder, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 and "not a git repository" in inside.stderr:
        return None
    if inside.returncode != 0:
        raise PlanError(f"git rev-parse failed: {inside.stderr.strip() or f'exit {inside.returncode}'}")
    if inside.stdout.strip() != "true":  # a folder inside .git: no work tree to chart
        return None
    head = _run(folder, "rev-parse", "-q", "--verify", "HEAD^{commit}")
    prefix = _git(folder, "rev-parse", "--show-prefix").strip()  # porcelain names are from the top of the repository
    # Every path under the folder that differs from HEAD: edited, staged, deleted or new (the overview charts new files too).
    status = _git(
        folder, "status", "--porcelain", "-z", "--no-renames", "--ignore-submodules=none", "--untracked-files=all", "--", "."
    )
    dirty = sorted(entry[3:].removeprefix(prefix) for entry in status.split("\0") if entry)
    return {"root": folder, "head": head.stdout.strip() if head.returncode == 0 else None, "dirty": dirty}


def _readable(root, path):
    """Whether a reader would chart `path` (under `root`) by its own rules: a Python or JS/TS source file that is
    not a test and not in a folder that language's reader skips (each reader has its own list) or a hidden one."""
    path = Path(path)
    if path.suffix == ".py":
        skipped, own = built._SKIP_DIRS, not built._is_test_file(path)
    elif path.suffix in javascript.PARSERS:
        skipped, own = javascript.SKIP, javascript._own(Path(root) / path)
    else:
        return False
    return own and not any(part in skipped or part.startswith(".") for part in path.parts[:-1])


def _touches_chart(snap, payload):
    """The uncommitted paths that could change what the overview draws: a charted file, a manifest it read,
    or a file a reader would chart (a new or deleted one included). A test, a notes file or a video is not one."""
    charted = {f.get("id") for f in payload.get("files") or []} | set(payload.get("packages_read") or [])
    return [path for path in snap["dirty"] if path in charted or _readable(snap["root"], path)]


def changed_files(root, start, end):
    """(changed, deleted) paths between commits `start` and `end`, relative to `root` and only under it."""
    for sha in (start, end):
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise PlanError(f"not a full commit id: {sha!r}")
    # -z: names exactly as stored; --no-renames: a move is a deletion and an addition, both named;
    # --ignore-submodules=none: a submodule moved to another commit is a change, whatever the config says.
    out = _git(
        root, "diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", "--no-textconv",
        "--ignore-submodules=none", "--relative", start, end, "--",
    )
    words = out.split("\0")
    changed, deleted = [], []
    for status, path in zip(words[0::2], words[1::2]):
        (deleted if status == "D" else changed).append(path)
    return sorted(changed), sorted(deleted)


def commit_subjects(root, start, end):
    """(subjects of the commits in start..end, newest first, at most MAX_COMMITS; how many in all)."""
    out = _git(root, "log", "--no-show-signature", "--format=%s", f"{start}..{end}", "--")
    subjects = out.splitlines()
    return subjects[:MAX_COMMITS], len(subjects)


def _member_file(member, boxes):
    box = boxes.get(member.get("id")) if isinstance(member, dict) else None
    if isinstance(box, dict) and box.get("file"):
        return box["file"]
    return member.get("file") or str(member.get("id", "")).split(":")[0]


def parts(payload):
    """Every component and shared helper file in the overview, with the files its functions sit in."""
    boxes = payload.get("boxes") or {}
    found = []
    for language, field in SECTIONS:
        info = payload.get(field) or {}
        for comp in info.get("components") or []:
            files = {_member_file(m, boxes) for m in comp.get("members") or []}
            found.append({"kind": "component", "language": language, "name": comp["name"], "files": files})
        for item in info.get("shared") or []:
            files = {_member_file(m, boxes) for m in item.get("members") or []}
            if item.get("file"):
                files.add(item["file"])
            name = item.get("file") or item["name"]  # the key the page opens a shared helper by
            found.append({"kind": "shared", "language": language, "name": name, "files": files})
    return found


def changes(snap, payload, start, end):
    """The changes.json answer for the overview `payload` drawn at `snap`: commits, the parts the changed files
    are in (only when drawn from exactly `end`), other changed files, deleted files."""
    root = snap["root"]
    changed, deleted = changed_files(root, start, end)
    subjects, total = commit_subjects(root, start, end)
    drawn = "other_commit" if snap["head"] != end else "uncommitted" if _touches_chart(snap, payload) else "match"
    hit, placed = [], set()
    if drawn == "match":
        for part in parts(payload):
            files = sorted(part["files"].intersection(changed))
            if files:
                hit.append({**part, "files": files})
                placed.update(files)
    return {
        "drawn": drawn,
        "commits": subjects,
        "commit_count": total,
        "parts": hit,
        "outside": [path for path in changed if path not in placed],
        "deleted": deleted,
    }
