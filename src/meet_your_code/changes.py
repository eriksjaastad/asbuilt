"""What one merge changed, from git and the overview alone (#9326, D-002, D-036).

`changes(root, payload, start, end)` asks git which files changed between two commits and
which commits are in the range, then names the components and shared helper files the
overview already puts those files in. A changed file in none of them, and a deleted file,
are named as such, never guessed into a component.
"""

import os
import re
import subprocess
from pathlib import Path

from meet_your_code.state import PlanError

SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SECTIONS = (("python", "components"), ("javascript", "js_components"))
MAX_COMMITS = 50  # a merge of a long branch still lists the first ones; the rest are counted
GIT_SECONDS = 10
# A hook exports these for its own repository; the server it starts must find the repository from `root`.
HOOK_ENV = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX", "GIT_COMMON_DIR")


def _git(root, *args):
    """git's output in `root`, or a PlanError saying why there is none. Never a shell; time-limited."""
    try:
        done = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=GIT_SECONDS,
            env={k: v for k, v in os.environ.items() if k not in HOOK_ENV},
        )
    except subprocess.TimeoutExpired:
        raise PlanError(f"git {args[0]} did not answer in {GIT_SECONDS} s") from None
    except OSError as exc:
        raise PlanError(f"git could not run: {exc}") from None
    if done.returncode != 0:
        raise PlanError(f"git {args[0]} failed: {done.stderr.strip() or f'exit {done.returncode}'}")
    return done.stdout


def changed_files(root, start, end):
    """(changed, deleted) paths between commits `start` and `end`, relative to `root` and only under it."""
    for sha in (start, end):
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise PlanError(f"not a full commit id: {sha!r}")
    # -z: names exactly as stored; --no-renames: a move is a deletion and an addition, both named.
    out = _git(
        root, "diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", "--no-textconv",
        "--relative", start, end, "--",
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


def changes(root, payload, start, end):
    """The changes.json answer: commits, changed components and shared helpers, other changed files, deleted files."""
    changed, deleted = changed_files(root, start, end)
    subjects, total = commit_subjects(root, start, end)
    head = _git(root, "rev-parse", "HEAD").strip()
    hit, placed = [], set()
    for part in parts(payload):
        files = sorted(part["files"].intersection(changed))
        if files:
            hit.append({**part, "files": files})
            placed.update(files)
    return {
        "at_head": head == end,  # the overview is drawn from the checkout; otherwise it may not match `to`
        "commits": subjects,
        "commit_count": total,
        "parts": hit,
        "outside": [path for path in changed if path not in placed],
        "deleted": deleted,
    }


def project_root(target):
    """The folder git runs in for `target`'s overview, or None when it is not inside a git checkout."""
    folder = Path(target)
    if not folder.is_dir():
        return None
    try:
        _git(folder, "rev-parse", "--git-dir")
    except PlanError:  # governance: allow-silent SF002: outside git the page simply has no merge to show
        return None
    return folder
