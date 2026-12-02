"""Build the deterministic teaching curriculum and "Questions You'll Be Asked" packet from parsing alone.

Usage: python -m meet_your_code.teach PATH

Turns the parser-proven overview of a Python or JavaScript/TypeScript file or folder
(`meet_your_code.overview.build`) into a structured teaching packet (`D-002`, `D-028`) with two modes:
- `vibe`: everyday words, real-world mental models, and clear explanations for vibe coders
  who want to own how their project works without reading raw syntax.
- `pro`: exact function/class names, their files and line numbers, timeout/try states,
  and parser-proven facts for technical code review.

Answers the five predictable technical questions people ask a builder about their code:
1. `secrets`: "Where do the secrets and configuration settings live?"
2. `network_failures`: "What happens when an external network call or command fails?"
3. `data_and_writes`: "Where does input enter, and where does the program write files or call AI models?"
4. `libraries`: "Which libraries does this project use, and what are they for?"
5. `architecture`: "How is this project organized, and is there any code nothing reaches?"

No AI model is called here. Every box ID, file path, line span, and fact comes strictly from
tree-sitter parsing and local manifest reading, and serves as the ground-truth curriculum
packet for the interactive AI Teacher.
"""

import argparse
import ast
import json
import re
import sys
import textwrap
from pathlib import Path

from meet_your_code import javascript, output, overview, why
from meet_your_code.state import PlanError

QUESTION_IDS = (
    "secrets",
    "network_failures",
    "data_and_writes",
    "libraries",
    "architecture",
)


def _line_span(box: dict) -> str:
    """A box's place in words, "lines 725-877 of app/net.py" or "line 4 of app/net.py": never the
    `file:725-877` form, which reads like a log (#9229) and which a model would copy into a lesson."""
    file_id = box.get("file", "")
    lines = box.get("lines") or []
    if len(lines) == 2:
        start, end = lines[0], lines[1]
        return f"line {start} of {file_id}" if start == end else f"lines {start}-{end} of {file_id}"
    return file_id


def _sorted_boxes(boxes: dict) -> list[dict]:
    """Return all charted boxes sorted deterministically by `(file, start_line, id)`."""
    return sorted(
        boxes.values(),
        key=lambda b: (
            b.get("file", ""),
            (b.get("lines") or [0])[0],
            b.get("id", ""),
        ),
    )


def _secrets_question(boxes: list[dict], unread: str = "") -> dict:
    """Build Q1 (`secrets`): where environment settings and API keys are read or changed."""
    items = []
    named_keys = []
    unnamed_count = 0
    for box in boxes:
        span = _line_span(box)
        for sec in box.get("security", []):
            fact = sec.get("fact") or {}
            if fact.get("kind") != "env":
                continue
            name = fact.get("name")
            how = fact.get("how", "read")
            if name and name not in named_keys:
                named_keys.append(name)
            elif not name:
                unnamed_count += 1
            items.append(
                {
                    "box_id": box["id"],
                    "box_name": box["name"],
                    "file": box["file"],
                    "lines": list(box.get("lines") or []),
                    "span": span,
                    "env_name": name,
                    "how": how,
                    "vibe": sec.get("plain", ""),
                    "pro": sec.get("expert", ""),
                }
            )

    if not items:
        vibe_summary = (
            "Meet Your Code found no environment variable reads (such as os.environ or process.env) in the code it read. "
            "If this project uses API keys or passwords, check that they are not hardcoded directly as text in a file."
        ) + unread
        pro_summary = "0 parser-proven environment touches (os.environ, os.getenv, process.env, Deno.env.get)."
    else:
        key_list = ", ".join(named_keys) if named_keys else "unnamed environment keys"
        extra = (
            f" (plus {unnamed_count} dynamic environment touch{'es' if unnamed_count != 1 else ''} where the key name is a variable)"
            if unnamed_count and named_keys
            else ""
        )
        vibe_summary = (
            f"Your code touches the environment in {len(items)} place{'s' if len(items) != 1 else ''}, "
            f"referencing {key_list}{extra}. "
            "Reading secrets and configuration from the environment keeps private keys out of your source code so they are not accidentally shared when you push to GitHub."
        )
        pro_summary = (
            f"{len(items)} parser-proven environment touch{'es' if len(items) != 1 else ''} across "
            f"{len({i['box_id'] for i in items})} box{'es' if len({i['box_id'] for i in items}) != 1 else ''}; "
            f"literal keys: {', '.join(named_keys) if named_keys else 'none'}; dynamic touches: {unnamed_count}."
        )

    return {
        "id": "secrets",
        "question": "Where do the secrets and configuration settings live?",
        "concept": (
            "Environment variables live on the computer running the program rather than inside the code files. "
            "That lets you share the code publicly without giving away your API keys or login secrets."
        ),
        "vibe_summary": vibe_summary,
        "pro_summary": pro_summary,
        "counts": {
            "total": len(items),
            "named_keys": len(named_keys),
            "dynamic_keys": unnamed_count,
        },
        "named_keys": named_keys,
        "box_ids": list(dict.fromkeys(i["box_id"] for i in items)),
        "items": items,
    }


def _network_failures_question(boxes: list[dict], unread: str = "") -> dict:
    """Build Q2 (`network_failures`): what happens when an external network call or command fails."""
    items = []
    caught_count = 0
    uncaught_count = 0
    unknown_catch_count = 0
    no_timeout_count = 0

    for box in boxes:
        span = _line_span(box)
        for sec in box.get("security", []):
            fact = sec.get("fact") or {}
            kind = fact.get("kind")
            if kind not in ("calls out", "net", "proc"):
                continue
            way = fact.get("way") or ("command" if kind == "proc" else "send")
            caught = fact.get("caught")  # True/False in Python security.py; None in JS
            timeout = fact.get("timeout")  # "passed", "none", "absent", or None
            host = fact.get("host")
            local = bool(fact.get("local"))

            if caught is True:
                caught_count += 1
                safety_vibe = "Wrapped in a try block so the function can catch a failure instead of crashing immediately."
            elif caught is False:
                uncaught_count += 1
                safety_vibe = "Not wrapped in a try block inside this function—if the call fails, the error stops this function unless a caller catches it."
            else:
                unknown_catch_count += 1
                safety_vibe = "Meet Your Code proved this call reaches out, without a try/catch proof on this call."

            if timeout in ("none", "absent"):
                no_timeout_count += 1
                timeout_vibe = "No timeout is set on this call, so it could wait indefinitely if the other side hangs."
            elif timeout == "passed":
                timeout_vibe = "Passes an explicit timeout so it will not wait forever."
            else:
                timeout_vibe = ""

            vibe_detail = " ".join(part for part in (sec.get("plain", ""), safety_vibe, timeout_vibe) if part)
            items.append(
                {
                    "box_id": box["id"],
                    "box_name": box["name"],
                    "file": box["file"],
                    "lines": list(box.get("lines") or []),
                    "span": span,
                    "way": way,
                    "call": fact.get("at") or "",  # the call as the parser showed it, like requests.post(...)
                    "host": host,
                    "local": local,
                    "caught": caught,
                    "timeout": timeout,
                    "repeats": bool(fact.get("repeats")),
                    "sends": bool(fact.get("sends")),
                    "vibe": vibe_detail,
                    "pro": sec.get("expert", ""),
                }
            )

    if not items:
        vibe_summary = (
            "Meet Your Code found no external network requests or shell commands in the code it read."
        ) + unread
        pro_summary = "0 parser-proven network requests, socket connections, or subprocess commands."
    else:
        parts = [
            f"Meet Your Code found {len(items)} place{'s' if len(items) != 1 else ''} where your code talks to the network or runs an outside command."
        ]
        if caught_count:
            parts.append(
                f"{caught_count} of them {'sits' if caught_count == 1 else 'sit'} inside a try block (a safety net that catches errors)."
            )
        if uncaught_count:
            parts.append(
                f"{uncaught_count} of them {'is' if uncaught_count == 1 else 'are'} not inside a try block in that function, meaning a failed request or command will raise an error up to whichever caller ran it."
            )
        if no_timeout_count:
            parts.append(
                f"{no_timeout_count} call{'s' if no_timeout_count != 1 else ''} {'omits a timeout or passes' if no_timeout_count == 1 else 'omit a timeout or pass'} timeout=None, which means a slow server or command could hang."
            )
        vibe_summary = " ".join(parts)
        pro_summary = (
            f"{len(items)} outbound call{'s' if len(items) != 1 else ''}: "
            f"{caught_count} inside try, {uncaught_count} not inside try, "
            f"{unknown_catch_count} try-unproven, {no_timeout_count} with proven missing/None timeout."
        )

    return {
        "id": "network_failures",
        "question": "What happens when an external network call or command fails?",
        "concept": (
            "Any time a program talks to another server or runs an outside command, that call can fail or freeze. "
            "A 'try' block acts like a safety net to catch failures gracefully, and a 'timeout' sets a stopwatch so your app never hangs forever."
        ),
        "vibe_summary": vibe_summary,
        "pro_summary": pro_summary,
        "counts": {
            "total": len(items),
            "caught": caught_count,
            "uncaught": uncaught_count,
            "unknown_catch": unknown_catch_count,
            "no_timeout": no_timeout_count,
        },
        "box_ids": list(dict.fromkeys(i["box_id"] for i in items)),
        "items": items,
    }


def _collect_entry_ways(comp_payload: dict | None, language: str) -> list[dict]:
    """Extract proven entry-point components and their `ways_in` from a Python or JS component payload."""
    if not isinstance(comp_payload, dict):
        return []
    entries = []
    for comp in comp_payload.get("components", []):
        entries.append(
            {
                "language": language,
                "name": comp.get("name", ""),
                "kind": comp.get("kind", "other"),
                "ways_in": list(comp.get("ways_in") or []),
                "roots": list(comp.get("roots") or []),
                "member_count": len(comp.get("members") or []),
            }
        )
    return entries


def _data_and_writes_question(payload: dict, boxes: list[dict]) -> dict:
    """Build Q3 (`data_and_writes`): where input enters and where files, commands, or AI models are touched."""
    entries = _collect_entry_ways(payload.get("components"), "python") + _collect_entry_ways(
        payload.get("js_components"), "javascript"
    )
    input_boxes = []
    write_boxes = []
    model_boxes = []

    for box in boxes:
        badges = box.get("badges") or []
        span = _line_span(box)
        record = {
            "box_id": box["id"],
            "box_name": box["name"],
            "file": box["file"],
            "lines": list(box.get("lines") or []),
            "span": span,
            "plain": list(box.get("plain") or []),
        }
        if "input" in badges:
            input_boxes.append(record)
        if "writes" in badges:
            write_boxes.append(record)
        if "model" in badges:
            model_boxes.append(record)

    referenced_ids = []
    for entry in entries:
        for root_id in entry["roots"]:
            if root_id not in referenced_ids:
                referenced_ids.append(root_id)
    for group in (input_boxes, write_boxes, model_boxes):
        for item in group:
            if item["box_id"] not in referenced_ids:
                referenced_ids.append(item["box_id"])

    vibe_parts = []
    if entries:
        kinds = sorted({e["kind"] for e in entries})
        vibe_parts.append(
            f"Work starts from {len(entries)} entry component{'s' if len(entries) != 1 else ''} ({', '.join(kinds)})."
        )
    else:
        vibe_parts.append("Meet Your Code did not find a standalone command, web route, or script entry point in this target.")

    if input_boxes:
        vibe_parts.append(
            f"{len(input_boxes)} function{'s directly read' if len(input_boxes) != 1 else ' directly reads'} typed user input."
        )
    if write_boxes:
        vibe_parts.append(
            f"{len(write_boxes)} function{'s write or change' if len(write_boxes) != 1 else ' writes or changes'} files on disk."
        )
    else:
        vibe_parts.append("No functions were proven to open or write files on disk directly.")
    if model_boxes:
        vibe_parts.append(
            f"{len(model_boxes)} function{'s call' if len(model_boxes) != 1 else ' calls'} an OpenAI or Anthropic AI model SDK."
        )

    pro_summary = (
        f"{len(entries)} entry component{'s' if len(entries) != 1 else ''}; "
        f"{len(input_boxes)} input-marked box{'es' if len(input_boxes) != 1 else ''}; "
        f"{len(write_boxes)} file-write-marked box{'es' if len(write_boxes) != 1 else ''}; "
        f"{len(model_boxes)} model-SDK-marked box{'es' if len(model_boxes) != 1 else ''}."
    )

    return {
        "id": "data_and_writes",
        "question": "Where does input enter, and where does the program write files or call AI models?",
        "concept": (
            "To understand any app, follow its front doors (entry points like commands, web routes, or pages) "
            "to the places that permanently change things (writing files to disk or sending prompts to an AI model)."
        ),
        "vibe_summary": " ".join(vibe_parts),
        "pro_summary": pro_summary,
        "counts": {
            "entry_components": len(entries),
            "input_boxes": len(input_boxes),
            "write_boxes": len(write_boxes),
            "model_boxes": len(model_boxes),
        },
        "box_ids": referenced_ids,
        "entries": entries,
        "inputs": input_boxes,
        "writes": write_boxes,
        "models": model_boxes,
    }


def _libraries_question(payload: dict) -> dict:
    """Build Q4 (`libraries`): why each third-party package is in the project."""
    pkgs = list(payload.get("packages") or [])
    runtime = [p for p in pkgs if not p.get("dev")]
    dev = [p for p in pkgs if p.get("dev")]
    manifests_read = list(payload.get("packages_read") or [])
    unreadable = list(payload.get("packages_unreadable") or [])
    not_read = list(payload.get("packages_not_read") or [])

    items = []
    for pkg in pkgs:
        summary = pkg.get("summary") or ""
        role = "development/testing tool" if pkg.get("dev") else "runtime library your app uses when it runs"
        vibe_line = (
            f"{pkg['name']} ({pkg['registry']}): {summary} [{role}]"
            if summary
            else f"{pkg['name']} ({pkg['registry']}): declared as a {role} (install the package locally to see its one-line summary)."
        )
        spec = pkg.get("spec") or "*"
        pro_line = f"{pkg['name']} {spec} ({pkg['registry']}, {'dev' if pkg.get('dev') else 'runtime'})"
        items.append(
            {
                "name": pkg["name"],
                "spec": pkg.get("spec", ""),
                "registry": pkg["registry"],
                "url": pkg.get("url"),
                "declared": list(pkg.get("declared") or []),  # [{file, line}] of its manifest lines
                "dev": bool(pkg.get("dev")),
                "tags": list(pkg.get("tags") or []),
                "summary": summary,
                "vibe": vibe_line,
                "pro": pro_line,
            }
        )

    if not pkgs:
        if unreadable:
            vibe_summary = (
                f"Meet Your Code found {', '.join(unreadable)}, but could not read it, so the package list is incomplete."
            )
        else:
            vibe_summary = (
                "No third-party packages were declared in pyproject.toml, requirements.txt, or package.json. "
                "This code relies on standard built-in language features."
            )
    else:
        vibe_summary = (
            f"Your project declares {len(runtime)} runtime librar{'ies' if len(runtime) != 1 else 'y'} "
            f"(needed for the app itself to run) and {len(dev)} development/testing tool{'s' if len(dev) != 1 else ''} "
            f"in {', '.join(manifests_read)}."
        )
        # Descriptions come only from packages installed beside the manifest: say how many have one.
        described = sum(1 for p in pkgs if p.get("summary"))
        if described == len(pkgs):
            vibe_summary += " The Packages panel shows each one with its makers' own one-line description."
        elif described:
            vibe_summary += (
                f" The Packages panel shows the makers' own one-line description for the {described} that are installed here;"
                " install the rest locally to see theirs."
            )
        else:
            vibe_summary += " None is installed here, so the Packages panel can't show what each one is for until you install them locally."
        if unreadable or not_read:
            vibe_summary += " Note: some manifest entries could not be read and are listed below so nothing is hidden."

    pro_summary = (
        f"{len(pkgs)} declared package{'s' if len(pkgs) != 1 else ''} "
        f"({len(runtime)} runtime, {len(dev)} dev) from {', '.join(manifests_read) if manifests_read else 'no manifests'}; "
        f"{len(unreadable)} unreadable manifest{'s' if len(unreadable) != 1 else ''}, "
        f"{len(not_read)} unread declaration{'s' if len(not_read) != 1 else ''}."
    )

    return {
        "id": "libraries",
        "question": "Which libraries does this project use, and what are they for?",
        "concept": (
            "AI coding agents often install third-party packages so they don't have to reinvent the wheel. "
            "Runtime packages ship inside your working app; dev packages are only used for testing, linting, or building."
        ),
        "vibe_summary": vibe_summary,
        "pro_summary": pro_summary,
        "counts": {
            "total": len(pkgs),
            "runtime": len(runtime),
            "dev": len(dev),
            "unreadable_manifests": len(unreadable),
            "not_read_declarations": len(not_read),
        },
        "manifests_read": manifests_read,
        "unreadable_manifests": unreadable,
        "not_read_declarations": not_read,
        "box_ids": [],
        "items": items,
    }


def _architecture_question(payload: dict, boxes: list[dict], unread: str = "") -> dict:
    """Build Q5 (`architecture`): how components, shared helpers, and unreached code fit together."""
    components_list = []
    shared_list = []
    unreached_list = []
    not_proven_list = []

    for language, key in (("python", "components"), ("javascript", "js_components")):
        info = payload.get(key)
        if not isinstance(info, dict):
            continue
        for comp in info.get("components", []):
            member_ids = [m["id"] for m in comp.get("members") or []]
            components_list.append(
                {
                    "language": language,
                    "name": comp.get("name", ""),
                    "kind": comp.get("kind", "other"),
                    "ways_in": list(comp.get("ways_in") or []),
                    "roots": list(comp.get("roots") or []),
                    "member_ids": member_ids,
                    "member_count": len(member_ids),
                }
            )
        for sh in info.get("shared", []):
            member_ids = [m["id"] for m in sh.get("members") or []]
            shared_list.append(
                {
                    "language": language,
                    "name": sh.get("name", ""),
                    "file": sh.get("file", ""),
                    "used_by": list(sh.get("used_by") or []),
                    "member_ids": member_ids,
                    "member_count": len(member_ids),
                }
            )
        for item in info.get("no_path_found", []):
            unreached_list.append(
                {
                    "language": language,
                    "box_id": item["id"],
                    "box_name": item["name"],
                    "file": item["id"].rsplit(":", 2)[0],
                }
            )
        for line in info.get("not_proven", []):
            not_proven_list.append(f"{language}: {line}")

    vibe_parts = [
        f"Your project has {len(payload.get('files') or [])} charted source file{'s' if len(payload.get('files') or []) != 1 else ''} "
        f"containing {len(boxes)} function or class box{'es' if len(boxes) != 1 else ''}, "
        f"organized into {len(components_list)} main component{'s' if len(components_list) != 1 else ''} "
        f"and {len(shared_list)} shared helper file{'s' if len(shared_list) != 1 else ''}."
    ]
    if unreached_list:
        vibe_parts.append(
            f"Meet Your Code found {len(unreached_list)} function or class box{'es' if len(unreached_list) != 1 else ''} "
            "with no direct call path from a known entry point. That does not prove they are dead code "
            "(frameworks or dynamic callbacks might call them), so they are good places to ask your agent about."
        )
    elif components_list and not not_proven_list and not unread:
        # Only when something was proven to run, nothing was left unproven, and every file was read.
        vibe_parts.append("Every charted function or class is reachable from a known entry point.")
    if unread:
        vibe_parts.append(unread.strip())

    pro_summary = (
        f"{len(payload.get('files') or [])} files, {len(boxes)} boxes, "
        f"{len(components_list)} components, {len(shared_list)} shared files, "
        f"{len(unreached_list)} boxes with no proven path from an entry point, "
        f"{len(not_proven_list)} unproven constructs."
    )

    box_ids = []
    for comp in components_list:
        for root_id in comp["roots"]:
            if root_id not in box_ids:
                box_ids.append(root_id)
    for item in unreached_list:
        if item["box_id"] not in box_ids:
            box_ids.append(item["box_id"])

    return {
        "id": "architecture",
        "question": "How is this project organized, and is there any code nothing reaches?",
        "concept": (
            "Meet Your Code groups your project into components starting from what can actually be run (commands, web routes, pages, scripts). "
            "Code used by two or more components goes into a shared helper box, and anything with no proven path from a front door is flagged so nothing hides in the dark."
        ),
        "vibe_summary": " ".join(vibe_parts),
        "pro_summary": pro_summary,
        "counts": {
            "files": len(payload.get("files") or []),
            "boxes": len(boxes),
            "components": len(components_list),
            "shared_files": len(shared_list),
            "no_path_found": len(unreached_list),
            "not_proven": len(not_proven_list),
        },
        "box_ids": box_ids,
        "components": components_list,
        "shared": shared_list,
        "no_path_found": unreached_list,
        "not_proven": not_proven_list,
    }


def _entry_map(payload: dict) -> dict[str, list[str]]:
    """Map each `box_id` to the entry component names proven to reach it (`D-002`)."""
    reached: dict[str, list[str]] = {}
    for key in ("components", "js_components"):
        info = payload.get(key)
        if not isinstance(info, dict):
            continue
        for comp in info.get("components") or []:
            cname = comp.get("name") or ""
            if not cname:
                continue
            for bid in (*(comp.get("roots") or []), *(m["id"] for m in (comp.get("members") or []))):
                holders = reached.setdefault(bid, [])
                if cname not in holders:
                    holders.append(cname)
        for sh in info.get("shared") or []:
            for m in sh.get("members") or []:
                holders = reached.setdefault(m["id"], [])
                for cname in m.get("used_by") or ():
                    if cname and cname not in holders:
                        holders.append(cname)
    return reached


def _reaching(entry_by_box: dict[str, list[str]], box_ids: list[str]) -> list[str]:
    """Unique entry component names proven to reach at least one box in `box_ids`."""
    return list(dict.fromkeys(c for bid in box_ids for c in entry_by_box.get(bid, ())))


def _attach_paths(payload: dict, questions: list[dict]) -> None:
    """Attach parser-proven `path` facts for the two chalk pictures on each question (`#9294`)."""
    by_box = _entry_map(payload)
    by_id = {q["id"]: q for q in questions}

    def _net_target(item: dict) -> str:
        return item["host"] or {"command": "outside command", "connect": "socket"}.get(item["way"], "network call")

    def _lane(items: list[dict]) -> tuple[str, list[str]]:
        reached = next((x for x in items if by_box.get(x["box_id"])), None)
        entry = by_box[reached["box_id"]][0] if reached else ""
        ordered = ([reached["box_name"]] if reached else []) + [x["box_name"] for x in items]
        return entry, list(dict.fromkeys(ordered))[:3]

    sec = by_id["secrets"]
    sec_items = sec["items"]
    sec_lead = next((i for i in sec_items if by_box.get(i["box_id"])), sec_items[0]) if sec_items else None
    sec_lead_entries = by_box.get(sec_lead["box_id"], []) if sec_lead else []
    sec_lead_keys = [sec_lead["env_name"]] if sec_lead and sec_lead.get("env_name") else []
    sec["path"] = {
        "entries": list(dict.fromkeys([*sec_lead_entries, *_reaching(by_box, sec["box_ids"])]))[:4],
        "keys": list(dict.fromkeys([*sec_lead_keys, *sec["named_keys"]]))[:4],
        "boxes": list(dict.fromkeys([*( [sec_lead["box_name"]] if sec_lead else [] ), *(i["box_name"] for i in sec_items)]))[:4],
        "lead_key": (sec_lead.get("env_name") or "dynamic key") if sec_lead else "",
        "lead_how": sec_lead.get("how", "read") if sec_lead else "",
    }

    net = by_id["network_failures"]
    net_items = net["items"]
    net_lead = next((i for i in net_items if by_box.get(i["box_id"])), net_items[0]) if net_items else None
    net_lead_entries = by_box.get(net_lead["box_id"], []) if net_lead else []
    net["path"] = {
        "entries": list(dict.fromkeys([*net_lead_entries, *_reaching(by_box, net["box_ids"])]))[:4],
        "boxes": list(dict.fromkeys([*( [net_lead["box_name"]] if net_lead else [] ), *(i["box_name"] for i in net_items)]))[:4],
        "targets": list(dict.fromkeys([*( [_net_target(net_lead)] if net_lead else [] ), *(_net_target(i) for i in net_items)]))[:4],
    }

    dw = by_id["data_and_writes"]
    in_entry, in_boxes = _lane(dw["inputs"])
    wr_entry, wr_boxes = _lane(dw["writes"])
    mo_entry, mo_boxes = _lane(dw["models"])
    dw["path"] = {
        "entries": [e["name"] for e in dw["entries"][:4]],
        "inputs": in_boxes,
        "writes": wr_boxes,
        "models": mo_boxes,
        "input_entry": in_entry,
        "write_entry": wr_entry,
        "model_entry": mo_entry,
    }

    lib = by_id["libraries"]
    m_read = lib["manifests_read"]
    py_manifests = [m for m in m_read if m in ("pyproject.toml", "requirements.txt")]
    has_pypi = any(i["registry"] == "pypi" for i in lib["items"])
    has_npm = any(i["registry"] == "npm" for i in lib["items"])
    active_m = [m for m in m_read if (m == "package.json" and has_npm) or (m != "package.json" and has_pypi)]

    def _pkg_label(pkg: dict) -> str:
        if len(m_read) <= 1:
            return pkg["name"]
        if pkg["registry"] == "npm":
            src = "package.json" if "package.json" in m_read else "npm"
        else:
            src = py_manifests[0] if len(py_manifests) == 1 else "PyPI"
        return f"{pkg['name']} ({src})"

    lib["path"] = {
        "manifests": (active_m or m_read)[:3],
        "runtime_names": [_pkg_label(i) for i in lib["items"] if not i["dev"]][:3],
        "dev_names": [_pkg_label(i) for i in lib["items"] if i["dev"]][:3],
    }

    arch = by_id["architecture"]
    sh_users = (arch["shared"][0].get("used_by") or []) if arch["shared"] else []
    arch["path"] = {
        "entry_names": list(dict.fromkeys([*sh_users, *(comp["name"] for comp in arch["components"])]))[:3],
        "shared_names": [sh["name"] for sh in arch["shared"][:3]],
        "unreached_names": [u["box_name"] for u in arch["no_path_found"][:3]],
    }


# A lesson for each component and shared helper file (#9295): what it is for and one real action walked
# through it, call by call, from parsed facts alone (D-002). The ids join the questions' ids in the packet,
# so teacher.explain and teacher.check_teach_back teach a lesson the way they teach a question.
LESSON_KINDS = ("component", "shared", "pair")  # a pair: how two components work together (#9296)
WALK_DEPTH = 5  # calls from the entry function: a longer walk stops teaching and starts listing
# How far out of the program each mark reaches, an AI model first: it breaks a tie between walk ends.
_MARK_ORDER = ("model", "calls out", "writes", "input", "env")
_MARK_WORDS = {
    "model": ("calls an AI model's SDK", "call an AI model's SDK"),
    # The mark alone also covers a client made but not used (requests.Session()): say "can", not "does".
    "calls out": (
        "uses code that can talk to the network or run outside programs",
        "use code that can talk to the network or run outside programs",
    ),
    "writes": ("writes or changes files", "write or change files"),
    "input": ("reads what a person types", "read what a person types"),
    "env": ("uses environment settings", "use environment settings"),
}
_JS_WRITES = ", browser storage or cookies"  # a JS writes mark also covers localStorage and document.cookie
_KIND_WORDS = {
    ("python", "commands"): "a command: you type it in a terminal to run it",
    ("python", "web pages"): "a web app: its code runs when a request reaches one of its routes",
    ("python", "scripts"): "a script: you start it yourself with Python",
    ("javascript", "commands"): "a command: you type it in a terminal to run it",
    ("javascript", "web pages"): "web code: it runs in a web page or answers web requests",
    ("javascript", "scripts"): "a script: the top-level code of its file runs it",
}
_KIND_ANALOGY = {
    "commands": "A command is like a labelled button on a machine: press it and the parts behind it run in order.",
    "web pages": "A web part is like a shop counter: a request walks up, the code behind the counter does the work, and an answer goes back.",
    "scripts": "A script is like a recipe card: start it, and it works from its first step onward.",
}
_ENV_HOW = {  # how: (with named keys, with no literal key name)
    "read": ("reads {} from the environment", "reads from the environment"),
    "check": ("checks whether {} is set", "checks whether an environment key is set"),
    "remove": ("removes {} from the environment", "removes a value from the environment"),
    "default": ("sets a default for {} in the environment", "sets a default in the environment"),
    "set": ("sets {} in the environment", "sets an environment value"),
    "write": ("changes {} in the environment", "changes the environment"),
}


def _and(names: list[str], most: int = 0) -> str:
    """`a`, `a and b`, or `a, b and c`; past `most` names (when given), `a, b, c and 4 more`."""
    if most and len(names) > most:
        return f"{', '.join(names[:most])} and {len(names) - most} more"
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _count(n: int) -> str:
    """`n` functions and classes, in words that read right for one."""
    return f"{n} function or class" if n == 1 else f"{n} functions and classes"


def _box_does(box: dict, language: str) -> list[str]:
    """What `box`'s own code is proven to do, from its marks and security facts (marks.py), in plain words."""
    phrases, env, seen = [], {}, set()
    for sec in box.get("security") or []:
        fact = sec.get("fact") or {}
        kind = fact.get("kind")
        if kind == "env":
            seen.add("env")
            env.setdefault(fact.get("how") or "read", []).append(fact.get("name") or "")
        elif kind in ("calls out", "net", "proc"):
            seen.add("calls out")
            way = fact.get("way") or ("command" if kind == "proc" else "send")
            words = {"command": "runs an outside command", "connect": "opens a network connection"}.get(
                way, "sends data in a network request" if fact.get("sends") else "makes a network request"
            )
            phrases.append(f"{words} to {fact['host']}" if fact.get("host") else words)
        elif kind == "input":
            seen.add("input")
            phrases.append("reads what a person types")
        elif kind == "file" and fact.get("how") == "write":
            seen.add("writes")
            phrases.append(_MARK_WORDS["writes"][0])
    for how, names in env.items():
        named, unnamed = _ENV_HOW.get(how, _ENV_HOW["read"])
        keys = list(dict.fromkeys(n for n in names if n))
        if keys:
            phrases.append(named.format(_and(keys, 3)))
        if not all(names):  # the operation is known even when the key is a variable or the whole mapping
            phrases.append(unnamed)
    for mark in box.get("badges") or []:
        if mark in _MARK_WORDS and mark not in seen:
            words = _MARK_WORDS[mark][0]
            phrases.append(words + _JS_WRITES if mark == "writes" and language == "javascript" else words)
    if any(p.startswith(("sends data", "makes a network request to")) for p in phrases):
        phrases = [p for p in phrases if p != "makes a network request"]  # the fuller one says it already
    return list(dict.fromkeys(phrases))


def _rank(box: dict) -> int:
    """Where `box`'s furthest-reaching mark sits in `_MARK_ORDER`; past the end when it has none.

    A class counts as unmarked: its marks come from methods that building it may never run."""
    if not box.get("name", "").endswith(")"):
        return len(_MARK_ORDER)
    return min((_MARK_ORDER.index(m) for m in box.get("badges") or [] if m in _MARK_ORDER), default=len(_MARK_ORDER))


def _call_names(box: dict) -> tuple[set[str], set[str]] | None:
    """The names a Python function calls in its own body, and those called inside an inner def, lambda or
    class it holds (which may never run); None when its text is not one whole function (cut short)."""
    try:
        body = ast.parse(textwrap.dedent(box.get("text") or "")).body
    except (SyntaxError, ValueError):
        body = []  # text cut at CHAR_CAP: which calls are its own is unknown, so the walk stops here
    fn = body[0] if len(body) == 1 else None
    if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    own: set[str] = set()
    inner: set[str] = set()
    todo = [(node, False) for node in fn.body]
    while todo:
        node, nested = todo.pop()
        nested = nested or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef))
        if isinstance(node, ast.Call):
            func = node.func
            (inner if nested else own).add(func.id if isinstance(func, ast.Name) else getattr(func, "attr", ""))
        todo.extend((child, nested) for child in ast.iter_child_nodes(node))
    return own, inner


def _steps_on(boxes: dict, cur: str, language: str) -> list[str]:
    """The calls a walk may follow out of `cur`: only a function's, since a class's arrows come from its
    methods (so a class ends a walk). In Python, a function with no calls in an inner def keeps every
    parsed call (an import alias included); one with them keeps only a call its own body makes by that
    name and no inner body does, since names alone cannot tell the two sites apart."""
    box = boxes[cur]
    if not box["name"].endswith(")"):
        return []
    calls = [c for c in box.get("calls") or [] if c in boxes]
    if language != "python":
        return calls  # a JS callback is how a page runs code: the caveat above the walk says it may wait
    names = _call_names(box)
    if names is None:
        return []
    own, inner = names
    if not inner:
        return calls
    return [c for c in calls if (n := boxes[c]["name"].removesuffix("()")) in own and n not in inner]


def _walk(boxes: dict, roots: list[str], allowed: set[str], language: str, ends: set[str] | None = None) -> list[str]:
    """One real path, as box ids, from an entry function along the parsed calls (`_steps_on`).

    Only boxes in `allowed` are stepped on, so the walk stays inside what the component finder put in
    this part. It ends at the deepest marked box (one of `ends`, when given) at most WALK_DEPTH calls
    in, the furthest-reaching mark breaking a tie, else at the nearest marked box further in; when none
    is marked, at the deepest box within WALK_DEPTH (the nearest one, for a shared file). A shortest path."""
    parent: dict[str, str | None] = {}
    order: list[str] = []
    for root in roots:
        if root in boxes and root in allowed and root not in parent:
            parent[root] = None
            order.append(root)
    depth = dict.fromkeys(order, 0)
    for cur in order:
        for nxt in _steps_on(boxes, cur, language):
            if nxt in allowed and nxt not in parent:
                parent[nxt], depth[nxt] = cur, depth[cur] + 1
                order.append(nxt)
    pool = [b for b in order if ends is None or b in ends]
    if not pool:
        return []
    near = [b for b in pool if depth[b] <= WALK_DEPTH]
    marked = [b for b in pool if _rank(boxes[b]) < len(_MARK_ORDER)]
    near_marked = [b for b in marked if depth[b] <= WALK_DEPTH]
    if near_marked:  # the deepest marked box (the longest walk teaches the most), then the furthest-reaching mark
        end = max(near_marked, key=lambda b: (depth[b], -_rank(boxes[b])))
    elif marked:
        end = marked[0]
    else:
        end = pool[0] if ends is not None or not near else near[-1]
    path = [end]
    while parent[path[-1]] is not None:
        path.append(parent[path[-1]])
    return path[::-1]


def _doer(name: str) -> str:
    """Who does it: a function by its name, a class as "code in" it (one of its methods does it)."""
    return name if name.endswith(")") else f"Code in {name}"


def _steps(boxes: dict, path: list[str], language: str, start_note: str) -> list[dict]:
    """Each box on `path` as a step: where it is, what its own code does, and the sentence that says so."""
    steps = []
    for i, bid in enumerate(path):
        box = boxes[bid]
        # A class reached on a walk is built, not proven to run any method: claim none of its marks.
        does = _box_does(box, language) if i == 0 or box["name"].endswith(")") else []
        where = _line_span(box)
        if i == 0:
            text = f"It starts at {box['name']}, {start_note}, at {where}."
        else:
            text = f"{_doer(boxes[path[i - 1]]['name'])} calls {box['name']}, at {where}."
        if does:
            text += f" {_doer(box['name'])} {_and(does)}."
        steps.append(
            {"box_id": bid, "box_name": box["name"], "file": box.get("file", ""), "lines": list(box.get("lines") or []), "span": where, "does": does, "text": text}
        )
    return steps


def _touches(boxes: dict, ids: list[str]) -> tuple[dict, list[str]]:
    """How many of `ids` carry each mark, and the environment keys they name, in `_MARK_ORDER` order."""
    counts = {m: 0 for m in _MARK_ORDER}
    keys: list[str] = []
    for bid in ids:
        box = boxes.get(bid) or {}
        for mark in set(box.get("badges") or []) & set(counts):
            counts[mark] += 1
        for sec in box.get("security") or []:
            fact = sec.get("fact") or {}
            if fact.get("kind") == "env" and fact.get("name") and fact["name"] not in keys:
                keys.append(fact["name"])
    return counts, keys


def _touch_sentence(counts: dict, keys: list[str], unread: str, own: bool, language: str) -> str:
    """One sentence of what the marked code does, or the plain absence of every mark (and what wasn't read)."""
    parts = []
    for mark in _MARK_ORDER[::-1]:  # settings first: they are read before anything goes out
        n = counts[mark]
        if not n:
            continue
        words = _MARK_WORDS[mark][0 if n == 1 else 1] + (_JS_WRITES if mark == "writes" and language == "javascript" else "")
        part = f"{n} {'function or class' if n == 1 else 'functions or classes'} {words}"
        if mark == "env" and keys:
            part += f" ({_and(keys, 4)})"
        parts.append(part)
    if not parts:
        return (
            f"None of {'its code' if own else 'the code it reaches'} is marked as using environment settings, "
            "reading what a person types, writing files, talking to the network or calling an AI model." + unread
        )
    return f"In {'its code' if own else 'the code it reaches'}, {_and(parts)}."


def _walk_facts(steps: list[dict], start: str = "the walk starts at") -> list[dict]:
    """The teach-back facts (#9297 shape) of a walk: each call, and what each step's own code does, with
    the name that marks it in an answer and the lines it was parsed from."""
    facts = []
    for i, s in enumerate(steps):
        at = {"file": s["file"], "lines": s["lines"]}
        text = f"{_doer(steps[i - 1]['box_name'])} calls {s['box_name']}" if i else f"{start} {s['box_name']}"
        facts.append({"name": s["box_name"], "text": text, **at})
        if s["does"]:
            facts.append({"name": s["box_name"], "text": f"{_doer(s['box_name'])} {_and(s['does'])}", **at})
    return facts


def _lesson(lid, kind, language, name, boxes, ids, path, start_note, purpose, ways, unread, analogy, users=()) -> dict:
    """The lesson dict: shaped like a question, so explain() and check_teach_back() take it as one."""
    steps = _steps(boxes, path, language, start_note)
    counts, keys = _touches(boxes, ids)
    files = list(dict.fromkeys(boxes[b].get("file", "") for b in ids if b in boxes))
    vibe = " ".join([*purpose, _touch_sentence(counts, keys, unread, kind == "shared", language)])
    marks = ", ".join(f"{m} {counts[m]}" for m in _MARK_ORDER if counts[m]) or "none"
    walk = " -> ".join(s["box_name"] for s in steps) or "none proven"
    pro = (
        f"{language} {'component' if kind == 'component' else 'shared file'} {name}: "
        f"{len(ids)} boxes in {len(files)} files; {len(ways)} ways in; marks: {marks}; "
        f"env keys: {', '.join(keys) or 'none'}; walk along parsed calls: {walk}."
    )
    if len(steps) > 1:
        check = f"In your own words: what is {name} for, and what happens between {steps[0]['box_name']} and {steps[-1]['box_name']}?"
    elif steps:
        check = f"In your own words: what is {name} for, and what does {steps[0]['box_name']} do?"
    else:
        check = f"In your own words: what is {name} for?"
    facts = _walk_facts(steps)
    for key in keys:  # every key, never the first few: one left out could be contradicted unchecked
        bid = next(b for b in ids if any(((x.get("fact") or {}).get("name")) == key for x in boxes[b].get("security") or []))
        facts.append({"name": key, "text": f"its code touches the environment setting {key}", "file": boxes[bid].get("file", ""), "lines": list(boxes[bid].get("lines") or [])})
    marked = [b for b in ids if _rank(boxes.get(b) or {}) < len(_MARK_ORDER)]
    return {
        "id": lid,
        "kind": kind,
        "language": language,
        "name": name,
        "question": f"What is {name} for?",
        "concept": (
            "A component is one thing your program does, starting from a way you can run it. Following one action "
            "from that way in, call by call, is how you learn what the part is for."
            if kind == "component"
            else "A shared helper file holds code that two or more components both reach, so a change there reaches all of them."
        ),
        "vibe_summary": vibe,
        "pro_summary": pro,
        "ways_in": list(ways),
        "used_by": list(users),
        "counts": {"boxes": len(ids), "files": len(files), **{m: counts[m] for m in _MARK_ORDER}},
        "named_keys": keys,
        "walk": steps,
        "analogy": analogy,
        "check_question": check,
        "facts": facts,
        "box_ids": list(dict.fromkeys([*(s["box_id"] for s in steps), *marked]))[:25],
    }


def _shared_by(info: dict) -> dict[str, list[str]]:
    """Component name -> the shared box ids it reaches, from one language's component list."""
    shared_by: dict[str, list[str]] = {}
    for sh in info.get("shared") or []:
        for m in sh.get("members") or []:
            for cname in m.get("used_by") or ():
                shared_by.setdefault(cname, []).append(m["id"])
    return shared_by


def component_lessons(payload: dict, unread: str = "") -> list[dict]:
    """One lesson per component and per shared helper file, Python then JavaScript, from the overview `payload`."""
    boxes = payload.get("boxes") or {}
    lessons = []
    for language, key in (("python", "components"), ("javascript", "js_components")):
        info = payload.get(key)
        if not isinstance(info, dict):
            continue
        shared_by = _shared_by(info)
        comps = {c.get("name"): c for c in info.get("components") or []}
        for comp in comps.values():
            name = comp.get("name") or ""
            own = [m["id"] for m in comp.get("members") or [] if m.get("id") in boxes]
            ids = [*own, *(b for b in shared_by.get(name, []) if b in boxes)]
            ways = list(comp.get("ways_in") or [])
            kind = comp.get("kind") or "other"
            kind_words = _KIND_WORDS.get((language, kind), "a part Meet Your Code found a way into, of no named kind")
            files = list(dict.fromkeys(boxes[b].get("file", "") for b in own))
            shared_files = [sh.get("name") for sh in info.get("shared") or [] if name in (sh.get("used_by") or [])]
            purpose = [
                f"{name} is {kind_words}.",
                f"Its way in is {ways[0]}." if len(ways) == 1 else f"It has {len(ways)} ways in, starting with {ways[0]}." if ways else "",
                f"It holds {_count(len(own))} in {len(files)} file{'' if len(files) == 1 else 's'}"
                + (f", and uses shared helpers in {_and(shared_files, 3)}." if shared_files else ".")
                if own
                else f"Every function it reaches sits in shared helper files: {_and(shared_files, 3)}.",
            ]
            path = _walk(boxes, list(comp.get("roots") or []), set(ids), language)
            analogy = _KIND_ANALOGY.get(kind, "This part is like a side door Meet Your Code found into your program.")
            lessons.append(
                _lesson(f"component:{language}:{name}", "component", language, name, boxes, ids, path,
                        f"an entry function of {name}", [p for p in purpose if p], ways, unread, analogy)
            )
        for sh in info.get("shared") or []:
            mine = [m["id"] for m in sh.get("members") or [] if m.get("id") in boxes]
            users = list(sh.get("used_by") or [])
            path, via = [], ""
            for cname in users:  # walk in from the first component whose entry functions reach a member
                comp = comps.get(cname) or {}
                reach = {m["id"] for m in comp.get("members") or []} | set(shared_by.get(cname, []))
                path = _walk(boxes, list(comp.get("roots") or []), reach, language, set(mine))
                if path:
                    via = cname
                    break
            label = sh.get("file") or sh.get("name") or ""
            purpose = [
                f"{label} is a shared helper file: code that {_and(users, 4)} all reach."
                if len(users) > 2
                else f"{label} is a shared helper file: code that {_and(users)} both reach.",
                f"It holds {_count(len(mine))}.",
            ]
            lessons.append(
                _lesson(f"shared:{language}:{label}", "shared", language, label, boxes, mine, path,
                        f"an entry function of {via}", purpose, [], unread,
                        "A shared helper file is like the tool crib in a workshop: several rooms walk over and borrow the same tools.",
                        users)
            )
    return lessons


def lesson_text(lesson: dict, style: str) -> str:
    """The lesson told from one of the five angles, offline, from the lesson's parsed walk alone."""
    if lesson.get("kind") == "pair":
        return pair_text(lesson, style)
    steps = lesson.get("walk") or []
    name = lesson["name"]
    if not steps:
        return (
            f"Meet Your Code has no step-by-step walk into {name}: its code is reached in a way the walk does not "
            "follow, such as loading a file, building a class or rendering a page. Read its functions one at a time below."
        )
    first, last = steps[0], steps[-1]
    does = f" {_doer(last['box_name'])} {_and(last['does'])}." if last["does"] else ""
    names = [s["box_name"] for s in steps]
    # Name the way in only when there is one: with several, which one leads to this walk is not parsed.
    ways = lesson.get("ways_in") or []
    door = ways[0] if len(ways) == 1 else ""
    if style == "analogy":
        start = f"Here the way in is {door}" if door else f"Here the walk starts at {first['box_name']}"
        return f"{lesson['analogy']} {start}, and this walk ends at {last['box_name']}.{does}"
    if style == "visual":
        if len(names) == 1 and not door:
            return f"Picture one box on its own: {first['box_name']}, where this part begins.{does}"
        row = " → ".join([*([door] if door else []), *names])
        return f"Picture a row of boxes joined by arrows: {row}. Each arrow is a call written in your code.{does}"
    if style == "pseudocode":
        lines = [f"Step 1: Begin at {first['box_name']}."]
        lines += [f"Step {i + 2}: {_doer(names[i])} calls {names[i + 1]}." for i in range(len(names) - 1)]
        if last["does"]:
            lines.append(f"Step {len(lines) + 1}:{does}")
        return " ".join(lines)
    if style == "story":
        middle = f", the work passes through {_and(names[1:-1])}" if len(names) > 2 else ""
        tail = f", and it reaches {last['box_name']}" if len(names) > 1 else ""
        return f"Follow one run where each of these calls happens: {first['box_name']} starts{middle}{tail}.{does}"
    # example: zoom in on the step the walk was chosen for
    hops = len(steps) - 1
    away = f"{hops} call{'' if hops == 1 else 's'} away from {first['box_name']}" if hops else "the entry function itself"
    what = f": {'it' if last['box_name'].endswith(')') else 'code in it'} {_and(last['does'])}" if last["does"] else ""
    return f"One concrete example: {last['box_name']}, at {last['span']}, is {away}{what}."


# How two components work together (#9296). Code that two components both reach is put in a shared
# helper file (components.find), so two components never call each other's own code: they meet in
# shared code. For each shared file a component reaches, the packet holds one link: the walk from its
# entry functions to the first function of that file it calls, and that crossing call. A pair's lesson
# is built from two links when asked (pair_lesson), since every pair of a large project is too many to send.
#
# What passes is read from the called box's own definition (its parameters), never from the call's
# argument text: the parse resolves which box a call reaches, but not which call site in the caller
# made that arrow (an import alias beside a same-named method looks the same by name), so argument
# text could be pinned to the wrong call (#9296 review).


def _definition(box: dict) -> ast.AST | None:
    """A Python box's whole def or class node; None when its text is cut short or is not one definition."""
    try:
        body = ast.parse(textwrap.dedent(box.get("text") or "")).body
    except (SyntaxError, ValueError):
        body = []  # text cut at CHAR_CAP: what it takes is unknown, so nothing is claimed
    node = body[0] if len(body) == 1 else None
    return node if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else None


def _takes(box: dict) -> dict:
    """What Python box `box` is written to take: a function's parameters (with declared types) and
    declared return type, or for a class, the parameters of the __init__ written in it, without self.
    Its definition says what it expects, not what a caller passes; {} when that is not in the box."""
    node = _definition(box)
    if isinstance(node, ast.ClassDef):  # building a class runs its __init__; an inherited one is not in the box
        node = next((n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"), None)
        skip = 1
    else:
        skip = 0
    if node is None:
        return {}
    a = node.args

    def named(arg, star="", optional=False):
        said = f"{star}{arg.arg}: {ast.unparse(arg.annotation)}" if arg.annotation else f"{star}{arg.arg}"
        return f"{said} (optional)" if optional else said  # it has a default, so a call may leave it out

    plain = [*a.posonlyargs, *a.args]
    takes = [named(x, optional=i >= len(plain) - len(a.defaults)) for i, x in enumerate(plain)][skip:]
    takes += [named(a.vararg, "*")] if a.vararg else []
    takes += [named(x, optional=d is not None) for x, d in zip(a.kwonlyargs, a.kw_defaults)]
    takes += [named(a.kwarg, "**")] if a.kwarg else []
    gives = ast.unparse(node.returns) if node.returns and not skip else None
    return {"takes": takes, "gives": gives}


_JS_DEFS = {"function_declaration", "generator_function_declaration", "function_expression", "function",
            "generator_function", "arrow_function", "class_declaration", "class"}


# Wrappers that leave a function's type as written: (f), f!, f satisfies T (an `as` cast can change it).
_JS_SEE_THROUGH = {"parenthesized_expression", "non_null_expression", "satisfies_expression"}


def _js_own_definition(box: dict, root) -> object | None:
    """The function or class the box is named for, when it is the one statement in the box's text.
    The text is whole lines, so it can also hold an inner callback, a wrapper call such as forwardRef
    (which changes what callers pass), or another declarator on the same line: only the box's own
    definition says what callers pass, and anything else gives None (#9311)."""
    stmts = [s for s in root.named_children if s.type != "comment"]
    if len(stmts) != 1:
        return None
    stmt, name = stmts[0], (box.get("name") or "").removesuffix("()")
    if stmt.type == "export_statement":
        value = stmt.child_by_field_name("value")  # export default <expression>
        if value is not None:
            return value if value.type in _JS_DEFS else None
        stmt = stmt.child_by_field_name("declaration")
    elif stmt.type == "expression_statement":  # module.exports = ..., exports.name = ...
        expr = stmt.named_children[0] if stmt.named_children else None
        right = expr.child_by_field_name("right") if expr is not None and expr.type == "assignment_expression" else None
        return right if right is not None and right.type in _JS_DEFS else None
    if stmt is None:
        return None
    if stmt.type in {"lexical_declaration", "variable_declaration"}:
        own = [d for d in stmt.named_children
               if d.type == "variable_declarator" and javascript._word(d.child_by_field_name("name")) == name]
        if len(own) != 1 or own[0].child_by_field_name("type") is not None:
            return None  # `const f: Shape = ...`: callers see the declared type, which the value's parameters may not match
        value = own[0].child_by_field_name("value")
        while value is not None and value.type in _JS_SEE_THROUGH:
            value = value.named_children[0] if value.named_children else None
        return value if value is not None and value.type in _JS_DEFS else None
    named = stmt.child_by_field_name("name")
    return stmt if stmt.type in _JS_DEFS and (named is None or javascript._word(named) == name) else None


def _js_signature(node) -> dict:
    """What function, method or signature `node` is written to take: its parameters as written (with
    any types and defaults), minus a TypeScript `this` parameter, which only types `this` and is never
    passed, and its declared return type."""
    params = node.child_by_field_name("parameters")
    one = node.child_by_field_name("parameter")  # x => ...
    found = [p for p in params.named_children if p.type != "comment"] if params else [one] if one else []
    found = [p for p in found if getattr(p.child_by_field_name("pattern"), "type", "") != "this"]
    takes = [re.sub(r"\s*\n\s*", " ", p.text.decode()) for p in found]  # a wrapped parameter on one line
    ret = node.child_by_field_name("return_type")
    return {"takes": takes, "gives": ret.text.decode().lstrip(":").strip() if ret is not None else None}


def _js_takes(box: dict) -> dict:
    """What a JavaScript/TypeScript box is written to take: its parameters as written and declared
    return type, or for a class, its own constructor's. When TypeScript overloads it, callers see only
    the overload forms, so those are given as `overloads` instead. {} when the text was cut short or
    does not hold the box's own function or class as its one statement (`_js_own_definition`)."""
    suffix = Path(box.get("file") or "").suffix
    if suffix not in javascript.PARSERS:
        return {}
    if written := box.get("overloads"):  # function overloads, parsed apart from the box (javascript._overloads)
        forms = [javascript._tree(suffix, s["text"].encode()).named_children for s in written]
        sigs = [f[0] for f in forms if len(f) == 1 and f[0].type == "function_signature" and not f[0].has_error]
        return {"overloads": [_js_signature(s) for s in sigs]} if len(sigs) == len(written) else {}
    if box.get("rest"):
        return {}
    node = _js_own_definition(box, javascript._tree(suffix, (box.get("text") or "").encode()))
    sigs = []
    if node is not None and node.type in ("class_declaration", "class"):
        body = node.child_by_field_name("body")
        # The constructor: named constructor, with no static, get, set, async or * before the name.
        ctors = [m for m in (body.named_children if body else []) if m.type in ("method_definition", "method_signature")
                 and javascript._word(m.child_by_field_name("name")) == "constructor"
                 and m.child_by_field_name("name").type == "property_identifier"
                 and not any(c.type in ("static", "get", "set", "async", "*") for c in m.children)]
        node = next((m for m in ctors if m.type == "method_definition"), None)
        sigs = [m for m in ctors if m.type == "method_signature"]  # constructor overloads
    if node is None or node.has_error or any(s.has_error for s in sigs):
        return {}
    return {"overloads": [_js_signature(s) for s in sigs]} if sigs else _js_signature(node)


def _crossing(boxes: dict, path: list[str], language: str) -> dict | None:
    """The call on `path` that crosses into the shared file (its last step), and, for Python, what the
    called function or class is written to take."""
    if len(path) < 2:
        return None  # the walk starts inside the shared file: no call crosses in
    caller, callee = boxes[path[-2]], boxes[path[-1]]
    cross = {
        "caller": caller["name"], "callee": callee["name"], "span": _line_span(caller),
        "file": caller.get("file", ""), "lines": list(caller.get("lines") or []),
        "callee_file": callee.get("file", ""), "callee_lines": list(callee.get("lines") or []),
        "builds": not callee["name"].endswith(")"),
        "init": "__init__" if language == "python" else "constructor",
    }
    cross.update(_takes(callee) if language == "python" else _js_takes(callee))
    if cross.get("overloads") and callee.get("overloads") and cross["callee_lines"]:  # cite the signatures too
        cross["callee_lines"][0] = callee["overloads"][0]["line"]
    return cross


def pair_links(payload: dict) -> dict:
    """{language: {component: [link]}}: for each shared helper file a component reaches, the parsed walk
    from its entry functions to the first function of that file it calls (`_walk`), and that call."""
    boxes = payload.get("boxes") or {}
    links: dict[str, dict[str, list[dict]]] = {}
    for language, key in (("python", "components"), ("javascript", "js_components")):
        info = payload.get(key)
        if not isinstance(info, dict):
            continue
        shared_by = _shared_by(info)
        comps = {c.get("name"): c for c in info.get("components") or []}
        mine_by = links.setdefault(language, {})
        for sh in info.get("shared") or []:
            mine = {m["id"] for m in sh.get("members") or [] if m.get("id") in boxes}
            for cname in sh.get("used_by") or []:
                comp = comps.get(cname) or {}
                reach = {m["id"] for m in comp.get("members") or []} | set(shared_by.get(cname, []))
                path = _walk(boxes, list(comp.get("roots") or []), reach, language, mine)
                path = path[: next((i + 1 for i, b in enumerate(path) if b in mine), 0)]  # up to where it crosses in
                mine_by.setdefault(cname, []).append({
                    "shared": sh.get("file") or sh.get("name") or "",
                    "walk": _steps(boxes, path, language, f"an entry function of {cname}"),
                    "cross": _crossing(boxes, path, language),
                })
    return links


def pair_id(language: str, a: str, other: str, b: str) -> str:
    """The lesson id for how component `a` (of `language`) and component `b` (of `other`) work together."""
    return f"pair:{language}:{a}|{other}:{b}"


def _handover(part: str, link: dict) -> str:
    """One sentence: where `part` crosses into the shared file, by the call and the box it sits in."""
    cross, steps = link.get("cross"), link.get("walk") or []
    if not steps:
        return f"{part} reaches it in a way the walk does not follow, such as loading the file, so no step-by-step path is shown from {part}."
    if not cross:
        return f"{part} starts right inside it, at {steps[0]['box_name']}."
    verb = "builds" if cross["builds"] else "calls"
    return f"{part} crosses in where {cross['caller']}, at {cross['span']}, {verb} {cross['callee']}."


def _takes_sentence(cross: dict) -> str:
    """What passes in: what the called function or class is written to take and give back, or "" when
    that was not parsed (cut-short text, an __init__ or constructor that is not written in the class)."""
    if cross and cross.get("overloads"):  # TypeScript overloads: callers see these forms, not the implementation's
        forms = [f"one takes {_and(f['takes']) if f['takes'] else 'nothing'}"
                 + (f" and gives back {f['gives']}" if f.get("gives") and not cross["builds"] else "") for f in cross["overloads"]]
        whose = f"Building {cross['callee']} runs its {cross['init']}, which" if cross["builds"] else cross["callee"]
        return f"{whose} is overloaded, written in {len(forms)} forms callers can use: {'; '.join(forms)}."
    if not cross or "takes" not in cross:
        return ""
    takes = _and(cross["takes"]) if cross["takes"] else "nothing"
    if cross["builds"]:
        return f"Building {cross['callee']} runs its {cross['init']}, written to take {takes}."
    gives = f" and give back {cross['gives']}" if cross.get("gives") else ""
    return f"{cross['callee']} is written to take {takes}{gives}."


def pair_lesson(packet: dict, lid: str) -> dict:
    """The lesson for how two components work together, `pair:<language>:<a>|<language>:<b>` (`pair_id`),
    from the packet's links alone (D-002); a PlanError when the id does not name two components."""
    comps = [(x.get("language"), x["name"]) for x in packet.get("lessons") or [] if x.get("kind") == "component"]
    found = [(x, y) for x in comps for y in comps if x != y and pair_id(*x, *y) == lid]
    if len(found) != 1:
        raise PlanError(f"unknown pair {lid!r}: name two components")
    (language, a), (other, b) = found[0]
    links = packet.get("links") or {}
    la = {x["shared"]: x for x in (links.get(language) or {}).get(a) or []}
    lb = {x["shared"]: x for x in (links.get(other) or {}).get(b) or []} if other == language else {}
    common = [s for s in la if s in lb]
    # Meet where both walks reach, else where one does: a file reached only by loading has no steps to show.
    meet = max(common, key=lambda s: (bool(la[s]["walk"]) and bool(lb[s]["walk"]), bool(la[s]["walk"] or lb[s]["walk"])), default="")
    sides = [(a, la[meet]), (b, lb[meet])] if meet else []
    question = f"How do {a} and {b} work together?"
    unread = " Some of the project could not be read, so there may be a path it did not see." if packet.get("problems") else ""
    if other != language:
        vibe = (
            f"{a} is {language.capitalize()} and {b} is {other.capitalize()}: Meet Your Code does not follow calls from "
            "one language into the other, so it found no parsed path between them. They may still work together through "
            "a bridge that runs one language from the other, over the network, or through files or a database."
        )
        pro = f"{language} component {a} and {other} component {b}: different languages; calls between languages are not followed."
        check = f"In your own words: what does it mean that Meet Your Code found no path between {a} and {b}?"
    elif not meet:
        vibe = (
            f"Meet Your Code found no parsed path between {a} and {b}: no function or class is reached by both, "
            "and neither calls the other's own code. They may still share data through files, a database or the "
            "network, or through a call it can't follow, such as one made through a variable." + unread
        )
        pro = f"{language} components {a} and {b}: no shared code reached by both and no call between them in the parse."
        check = f"In your own words: what does it mean that Meet Your Code found no path between {a} and {b}?"
    else:
        others = [s for s in common if s != meet]
        crosses = [link["cross"] for _, link in sides if link.get("cross")]
        takes = list(dict.fromkeys(t for c in crosses if (t := _takes_sentence(c))))
        unknown = sum(not _takes_sentence(c) for c in crosses)  # cut-short text, an inherited __init__ or constructor
        unread_calls = (
            "What that call hands over is not read here." if len(crosses) == 1
            else "What one of those calls hands over is not read here." if unknown == 1
            else "What those calls hand over is not read here."
        )
        vibe = " ".join([
            f"Meet Your Code found no call from {a} or {b} into the other's own code: they meet in the shared helper file {meet}, which both reach.",
            *(_handover(part, link) for part, link in sides),
            *takes,
            *([unread_calls] if unknown else []),
            *([f"They also both reach {_and(others, 3)}."] if others else []),
            *(["That is what the code is written to take, not the values it holds when the program runs, and data "
               "passed through files, a database or the network is not followed."] if takes else []),
        ])
        walks = "; ".join(f"{part}: {' -> '.join(s['box_name'] for s in link['walk']) or 'no walk'}" for part, link in sides)
        handovers = "; ".join(
            f"{c['caller']} -> {c['callee']} at {c['span']}"
            + (f", takes ({', '.join(c['takes'])})" if "takes" in c else "")
            + (", overloaded: " + " | ".join(f"({', '.join(f['takes'])})" + (f" -> {f['gives']}" if f.get("gives") else "")
                                             for f in c["overloads"]) if c.get("overloads") else "")
            + (f" -> {c['gives']}" if c.get("gives") else "")
            for c in crosses
        )
        pro = (
            f"{language} components {a} and {b} meet in shared file {meet}"
            + (f" (also both reach: {', '.join(others)})" if others else "")
            + f"; walks along parsed calls: {walks}"
            + (f"; crossings: {handovers}" if handovers else "")
            + "."
        )
        check = f"In your own words: where do {a} and {b} meet, and what does each hand over there?"
    facts, box_ids = [], []
    for part, link in sides:
        facts += _walk_facts(link["walk"], f"{part} starts at")
        box_ids += [s["box_id"] for s in link["walk"]]
        cross = link.get("cross") or {}
        if (said := _takes_sentence(cross)):
            facts.append({"name": cross["callee"], "text": said.removesuffix("."), "file": cross["callee_file"], "lines": cross["callee_lines"]})
    if meet:
        facts.append({"name": meet.rsplit("/", 1)[-1], "text": f"{a} and {b} both reach code in {meet}", "file": meet, "lines": []})
    return {
        "id": lid,
        "kind": "pair",
        "language": language,
        "languages": [language, other],
        "name": f"{a} and {b}",
        "parts": [a, b],
        "meet": meet,
        "also_meet": [s for s in common if s != meet],
        "question": question,
        "concept": (
            "Two parts of a program work together through code they both call. Where a call crosses from one part "
            "into that shared code, what the called function is written to take is what can pass in."
        ),
        "vibe_summary": vibe,
        "pro_summary": pro,
        "sides": [{"part": part, "walk": link["walk"], "cross": link.get("cross")} for part, link in sides],
        "analogy": (
            "Two parts that share a helper file are like two kitchens sending orders to the same bakery: neither "
            "walks into the other's kitchen, but both hand an order across the same counter."
            if meet
            else "Two parts with no shared path are like two shops on one street with no door between them that Meet Your Code can see."
        ),
        "check_question": check,
        "facts": facts,
        "box_ids": list(dict.fromkeys(box_ids))[:25],
    }


def pair_text(lesson: dict, style: str) -> str:
    """A pair lesson told from one of the five angles, offline, from its parsed walks alone."""
    a, b = lesson["parts"]
    sides = [s for s in lesson.get("sides") or [] if s["walk"]]
    meet = lesson.get("meet")
    if not meet:
        return {
            "analogy": f"{lesson['analogy']} If {a} and {b} share anything, it goes through something parsing does not follow, such as a file or a database.",
            "visual": f"Picture two separate rows of boxes, {a} and {b}, with no arrow from one row into the other and no box both rows reach.",
            "pseudocode": f"Step 1: Start at {a}. Step 2: Follow every parsed call. Step 3: None of them reaches code that {b} reaches.",
            "story": f"Follow {a} call by call, then {b}: the two trails never cross in the code Meet Your Code parsed.",
            "example": f"One concrete example: no function or class that {a} reaches is among those {b} reaches.",
        }[style]
    if not sides:
        return f"Both {a} and {b} reach code in {meet}, but along a way the walk does not follow, such as loading the file, so there is no step-by-step path to show."
    rows = [f"{s['part']}: {' → '.join(x['box_name'] for x in s['walk'])}" for s in sides]
    ends = _and(list(dict.fromkeys(s["walk"][-1]["box_name"] for s in sides)))
    if style == "analogy":
        counters = "; ".join(f"{s['part']} hands its order over at {s['walk'][-1]['box_name']}" for s in sides)
        return f"{lesson['analogy']} Here the counter is {meet}: {counters}."
    if style == "visual":
        return f"Picture {'two rows' if len(rows) > 1 else 'a row'} of boxes that end in {meet}. {'. '.join(rows)}. Each arrow is a call written in your code."
    if style == "pseudocode":
        lines, n = [], 1
        for s in sides:
            names = [x["box_name"] for x in s["walk"]]
            lines.append(f"Step {n}: {s['part']} begins at {names[0]}.")
            n += 1
            for i in range(len(names) - 1):
                lines.append(f"Step {n}: {_doer(names[i])} calls {names[i + 1]}.")
                n += 1
        lines.append(f"Step {n}: Both reach code in {meet}.")
        return " ".join(lines)
    if style == "story":
        runs = [f"a run of {s['part']} starts at {s['walk'][0]['box_name']} and reaches {s['walk'][-1]['box_name']}" for s in sides]
        return f"Two separate runs, each along calls written in your code: {_and(runs)}. That is how both end up in {meet}, at {ends}."
    # example: zoom in on one crossing call
    side = next((s for s in sides if "takes" in (s.get("cross") or {})), sides[0])
    cross = side.get("cross")
    if not cross:
        return f"One concrete example: {side['part']} starts right inside {meet}, at {side['walk'][0]['box_name']}, {side['walk'][0]['span']}."
    takes = _takes_sentence(cross)
    verb = "builds" if cross["builds"] else "calls"
    return (
        f"One concrete example: inside {cross['caller']}, at {cross['span']}, {side['part']} {verb} {cross['callee']}, "
        f"and that is where it crosses into {meet}." + (f" {takes}" if takes else "")
    )


def _attach_spots(boxes: dict, questions: list[dict]) -> None:
    """Give each entry, component and no-path box the parsed file and lines of its box (`#9297`).

    A teach-back ties every fact to a line of code; ids are never parsed for this, only looked up.
    """

    def spot(box_id) -> dict | None:
        box = boxes.get(box_id) if isinstance(box_id, str) else None
        if not isinstance(box, dict) or not box.get("file"):
            return None
        return {"box_name": box.get("name", ""), "file": box["file"], "lines": list(box.get("lines") or [])}

    by_id = {q["id"]: q for q in questions}
    for group in (*by_id["data_and_writes"]["entries"], *by_id["architecture"]["components"]):
        group["root_at"] = next((s for s in map(spot, group.get("roots") or []) if s), None)
    for item in by_id["architecture"]["no_path_found"]:
        found = spot(item.get("box_id"))
        item["lines"] = found["lines"] if found else []


def _safe_problems(payload: dict) -> list[str]:
    """Return `overview.problems(payload)` when `payload` has the full overview keys, else `[]`."""
    required = ("skipped", "not_read", "js_error", "components", "js_components", "packages_unreadable", "packages_not_read")
    if all(k in payload for k in required):
        return overview.problems(payload)
    return []


def from_overview(payload: dict, why_payload: dict | None = None) -> dict:
    """Build the deterministic teaching curriculum packet from an existing `overview.build` `payload`."""
    boxes_dict = payload.get("boxes") or {}
    sorted_b = _sorted_boxes(boxes_dict)
    problems = _safe_problems(payload)
    # An absence ("no network calls") is only as good as what was read: say when it wasn't everything.
    unread = (
        " Some of the project could not be read, so there may be more than this (Meet Your Code lists what it skipped)."
        if problems or payload.get("skipped") or payload.get("not_read") or payload.get("js_error")
        else ""
    )
    questions = [
        _secrets_question(sorted_b, unread),
        _network_failures_question(sorted_b, unread),
        _data_and_writes_question(payload, sorted_b),
        _libraries_question(payload),
        _architecture_question(payload, sorted_b, unread),
    ]
    _attach_paths(payload, questions)
    _attach_spots(boxes_dict, questions)
    result = {
        "project": payload.get("project", ""),
        "modes": {
            "vibe": "Everyday language, analogies, and big-picture flow for builders and creators.",
            "pro": "Exact code signatures, files and line numbers, and parser-proven rules for technical review.",
        },
        "questions": questions,
        "lessons": component_lessons(payload, unread),
        "links": pair_links(payload),
        "problems": problems,
        "box_ids": [b["id"] for b in sorted_b],
    }
    if why_payload is not None:
        result["why"] = why_payload
    return result


def build(target: Path | str) -> dict:
    """Build the deterministic teaching curriculum packet for `target` (a Python or JS/TS file or folder)."""
    ov = overview.build(target)
    file_ids = [f["id"] for f in ov.get("files") or []]
    why_data = why.build(target, file_ids=file_ids)
    return from_overview(ov, why_payload=why_data)


def main(argv: list[str] | None = None) -> int:
    """Print the teaching curriculum packet as JSON to stdout and any unread items to stderr."""
    parser = argparse.ArgumentParser(
        prog="python -m meet_your_code.teach",
        description="Build the deterministic 'Questions You'll Be Asked' teaching curriculum for a project.",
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
        packet = build(args.path)
    except (PlanError, OSError) as exc:
        return output.fail("meet_your_code.teach", exc)
    for line in packet["problems"]:
        print(f"meet_your_code.teach: {line}", file=sys.stderr)
    print(json.dumps(packet, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
