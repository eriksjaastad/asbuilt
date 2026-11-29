"""Recover the historical 'why' behind a project's files and decisions from git history and decision docs.

Usage: python -m meet_your_code.why PATH

Parsing proves *what* the code does today, never *why* it was built that way—and an AI
coding agent's reasoning disappears when its terminal session closes (`D-028`). This module
recovers the real written reasons from two local sources without ever calling an AI model
or guessing:
1. **Decision documents (`DECISIONS.md`):** Extracts decision entries (`## D-NNN ...`) with
   their ID, title, first summary sentence, and any card/PR numbers
   (`#1234`, `PR #12`) mentioned in the heading or body.
2. **Git commit history (`git log`):** Reads the recent commit subjects touching the repository
   and each charted file, extracting commit hashes, dates, subjects, and referenced card/PR
   numbers (`#1234`).

If `PATH` is not inside a git repository, has no commits yet, or has no `DECISIONS.md`,
the payload reports that cleanly (`is_git_repo: False` / `decisions: []`) without failing.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from meet_your_code import output
from meet_your_code.state import PlanError

_DECISION_HEADING_RE = re.compile(
    r"^##\s+(D-\d+)\s+(.+?)\s*$"
)
_REF_RE = re.compile(r"(?:PR\s*)?#(\d+)\b", re.IGNORECASE)
_DECISION_ID_RE = re.compile(r"\b(D-\d+)\b")
_GIT_COMMIT_MARKER = "\x1e"
_GIT_FIELD_SEP = "\x1f"


def _extract_refs(text: str) -> list[str]:
    """Return unique `#NNN` card or PR references found in `text`, in order of appearance."""
    seen = []
    for match in _REF_RE.finditer(text):
        ref = f"#{match.group(1)}"
        if ref not in seen:
            seen.append(ref)
    return seen


def _extract_decision_ids(text: str) -> list[str]:
    """Return unique `D-NNN` decision IDs found in `text`, in order of appearance."""
    seen = []
    for match in _DECISION_ID_RE.finditer(text):
        did = match.group(1)
        if did not in seen:
            seen.append(did)
    return seen


def _first_sentence(lines: list[str]) -> str:
    """Return the first non-empty prose line or sentence from a decision body."""
    paragraph = []
    for raw in lines:
        stripped = raw.strip()
        if not stripped:
            if paragraph:
                break
            continue
        cleaned = re.sub(r"^[-*]\s+", "", stripped)
        cleaned = re.sub(r"^\d+\.\s+", "", cleaned)
        paragraph.append(cleaned)
        if "." in cleaned:
            break
    joined = " ".join(paragraph)
    if not joined:
        return ""
    dot = joined.find(". ")
    if dot != -1:
        return joined[: dot + 1].strip()
    return joined[:240].strip()


def parse_decisions_text(text: str) -> list[dict]:
    """Parse `DECISIONS.md` markdown `text` into a list of structured decision dicts."""
    decisions = []
    current = None
    body_lines: list[str] = []

    def flush():
        if current is None:
            return
        body_text = "\n".join(body_lines).strip()
        summary = _first_sentence(body_lines)
        refs = _extract_refs(current["title"] + "\n" + body_text)
        decisions.append(
            {
                "id": current["id"],
                "title": current["title"],
                "summary": summary,
                "refs": refs,
            }
        )

    for line in text.splitlines():
        match = _DECISION_HEADING_RE.match(line)
        if match:
            flush()
            current = {
                "id": match.group(1),
                "title": match.group(2).strip(),
            }
            body_lines = []
        elif current is not None:
            if line.startswith("# "):
                continue
            body_lines.append(line)
    flush()
    return decisions


def _locate_repo_root(target: Path) -> Path:
    """Walk up from `target` to the nearest directory containing `.git` or `DECISIONS.md`, else `target`'s folder."""
    start = target.resolve()
    folder = start.parent if start.is_file() else start
    for candidate in (folder, *folder.parents):
        if (candidate / ".git").exists() or (candidate / "DECISIONS.md").is_file():
            return candidate
    return folder


def _read_decisions_file(root: Path) -> tuple[str | None, list[dict]]:
    """Read `DECISIONS.md` in `root` if present, returning `(filename, decisions_list)`."""
    for name in ("DECISIONS.md", "decisions.md"):
        candidate = root / name
        if candidate.is_file() and not candidate.is_symlink():
            raw = None
            try:
                raw = candidate.read_text(encoding="utf-8-sig")
            except (OSError, UnicodeDecodeError):
                raw = None
            if raw is not None:
                return name, parse_decisions_text(raw)
    return None, []


def _run_git_log(repo_root: Path, max_commits: int) -> tuple[bool, list[dict], str | None]:
    """Run `git log` in `repo_root`: `(is_git_repo, commits_with_files, why git could not be read)`."""
    if not (repo_root / ".git").exists():
        return False, [], None
    fmt = f"{_GIT_COMMIT_MARKER}%h{_GIT_FIELD_SEP}%cs{_GIT_FIELD_SEP}%s"
    cmd = [
        "git",
        "-c",
        "core.quotePath=false",  # name non-ASCII files as they are, so their history still matches
        "-C",
        str(repo_root),
        "log",
        f"-n{max_commits}",
        f"--pretty=format:{fmt}",
        "--name-only",
    ]
    proc, failed = None, None
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        failed = f"git could not run: {type(exc).__name__}"
    if proc is not None and proc.returncode != 0:
        failed = (proc.stderr.strip().splitlines() or [f"git log exited {proc.returncode}"])[0]
    if failed is not None or proc is None:
        return True, [], failed or "git could not run"

    commits = []
    for chunk in proc.stdout.split(_GIT_COMMIT_MARKER):
        chunk = chunk.strip()
        if not chunk:
            continue
        lines = chunk.splitlines()
        header = lines[0]
        parts = header.split(_GIT_FIELD_SEP)
        if len(parts) != 3:
            continue
        short_hash, date_str, subject = parts[0].strip(), parts[1].strip(), parts[2].strip()
        touched = [
            line.strip()
            for line in lines[1:]
            if line.strip()
        ]
        commits.append(
            {
                "hash": short_hash,
                "date": date_str,
                "subject": subject,
                "refs": _extract_refs(subject),
                "decisions": _extract_decision_ids(subject),
                "files": touched,
            }
        )
    return True, commits, None


def _match_file_commits(
    file_ids: list[str],
    target_rel_prefix: str,
    commits: list[dict],
    per_file_limit: int = 3,
) -> dict[str, list[dict]]:
    """Map each charted `file_id` to up to `per_file_limit` recent commits that touched it."""
    by_file: dict[str, list[dict]] = {fid: [] for fid in file_ids}
    if not commits or not file_ids:
        return by_file

    # Build lookup from repo-relative path to charted file_id.
    repo_to_fid: dict[str, str] = {}
    for fid in file_ids:
        repo_to_fid[fid] = fid
        if target_rel_prefix:
            prefixed = f"{target_rel_prefix}/{fid}".strip("/")
            repo_to_fid[prefixed] = fid

    for commit in commits:
        entry = {
            "hash": commit["hash"],
            "date": commit["date"],
            "subject": commit["subject"],
            "refs": commit["refs"],
            "decisions": commit["decisions"],
        }
        seen_fids = set()
        for touched in commit["files"]:
            fid = repo_to_fid.get(touched)
            if fid is None and "/" in touched:
                # Single-file chart where fid is the basename.
                base = touched.rsplit("/", 1)[-1]
                if base in repo_to_fid and len(file_ids) == 1:
                    fid = repo_to_fid[base]
            if fid is not None and fid not in seen_fids:
                seen_fids.add(fid)
                if len(by_file[fid]) < per_file_limit:
                    by_file[fid].append(entry)
    return by_file


def build(
    target: Path | str,
    file_ids: list[str] | None = None,
    max_commits: int = 30,
) -> dict:
    """Recover the historical 'why' for `target` from `DECISIONS.md` and `git log`."""
    path = Path(target)
    if not path.exists():
        raise PlanError(f"{path.name}: no such file or folder")
    resolved = path.resolve()
    repo_root = _locate_repo_root(resolved)
    target_dir = resolved.parent if resolved.is_file() else resolved
    rel_prefix = ""
    if target_dir != repo_root and repo_root in target_dir.parents:
        rel_prefix = target_dir.relative_to(repo_root).as_posix()

    decisions_file, decisions = _read_decisions_file(repo_root)
    is_git_repo, raw_commits, git_error = _run_git_log(repo_root, max_commits=max_commits)

    recent_commits = [
        {
            "hash": c["hash"],
            "date": c["date"],
            "subject": c["subject"],
            "refs": c["refs"],
            "decisions": c["decisions"],
            "files": c["files"],
        }
        for c in raw_commits[:10]
    ]

    tracked_files = list(file_ids) if file_ids is not None else []
    if not tracked_files and resolved.is_file():
        tracked_files = [resolved.name]
    file_history = _match_file_commits(tracked_files, rel_prefix, raw_commits)

    vibe_parts = []
    if decisions:
        vibe_parts.append(
            f"Recovered {len(decisions)} written product/architecture decision{'s' if len(decisions) != 1 else ''} from {decisions_file}."
        )
    if recent_commits:
        vibe_parts.append(
            f"Read {len(raw_commits)} recent git commit message{'s' if len(raw_commits) != 1 else ''} about what changed."
        )
    if git_error:
        # A failed read is not an empty history: never tell someone with commits to start writing them.
        vibe_parts.append(f"Meet Your Code could not read this project's git history ({git_error}).")
    if not vibe_parts:
        vibe_parts.append(
            "No DECISIONS.md file or git commit history was found for this path yet. "
            "Writing commit messages, PR descriptions, or a DECISIONS.md file lets Meet Your Code teach the 'why' behind your code."
        )

    pro_summary = (
        f"decisions_file={decisions_file or 'none'} ({len(decisions)} entries); "
        f"is_git_repo={is_git_repo} ({len(raw_commits)} commits scanned)."
    )

    return {
        "is_git_repo": is_git_repo,
        "git_error": git_error,
        "decisions_file": decisions_file,
        "decisions": decisions,
        "recent_commits": recent_commits,
        "file_history": file_history,
        "vibe_summary": " ".join(vibe_parts),
        "pro_summary": pro_summary,
    }


def main(argv: list[str] | None = None) -> int:
    """Print the recovered 'why' history as JSON to stdout."""
    parser = argparse.ArgumentParser(
        prog="python -m meet_your_code.why",
        description="Recover the historical 'why' behind a project from DECISIONS.md and git history.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=Path("."),
        type=Path,
        help="project directory or source file (default: current directory)",
    )
    args = parser.parse_args(argv)
    try:
        payload = build(args.path)
    except (PlanError, OSError) as exc:
        return output.fail("meet_your_code.why", exc)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
