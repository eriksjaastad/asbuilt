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
import json
import sys
from pathlib import Path

from meet_your_code import output, overview, why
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
