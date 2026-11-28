"""Interactive AI Teacher and Teach-Back verifier built on As-Built's deterministic curriculum (`D-002`, `D-028`).

Usage:
  python -m asbuilt.teacher PATH --question secrets [--style analogy|visual|pseudocode|pro] [--follow-up "..."]
  python -m asbuilt.teacher PATH --question secrets --teach-back "My explanation..."

As-Built separates the **curriculum and truth map** (`asbuilt.teach` + `asbuilt.why`) from the
**live teacher** (`asbuilt.connections.ask`):
1. `explain(packet, question_id, style, follow_up, connection)`:
   Packages the parser-proven facts and historical decisions/commits for `question_id` into a
   pedagogical prompt tailored to the student's chosen learning style (`analogy`, `visual`,
   `pseudocode`, or `pro`). When `ASBUILT_MODEL` is unset (the default `Mock` connection),
   returns a deterministic lesson directly from the parsed curriculum packet without calling out.
   When a live model replies, every cited `box_id` is validated against `packet["box_ids"]`
   (`D-002`: any unknown box ID is refused with `PlanError`).
2. `check_teach_back(packet, question_id, student_text, connection)`:
   Checks the student's own-words explanation against the parser-proven facts for `question_id`.
   In default `Mock` mode, performs a deterministic keyword/fact check against the question's
   named keys, hosts, boxes, and packages so offline users and tests get real feedback. In live
   AI Teacher mode, validates the model's structured JSON feedback (`verdict`, `what_you_nailed`,
   `what_to_add`, `coach_reply`, `box_ids`) and refuses any reply that invents a box ID.
"""

import argparse
import json
import sys
from pathlib import Path

from asbuilt import output, teach
from asbuilt.connections import ConnectionFailed, ask
from asbuilt.plan import _object
from asbuilt.state import PlanError

STYLES = ("analogy", "visual", "pseudocode", "pro")
VERDICTS = ("solid", "partial", "needs_review")
_MOCK_REPLY = '{"notes": []}'

_STYLE_GUIDANCE = {
    "analogy": (
        "Teach using a concrete, everyday real-world analogy (like a workshop, studio, post office, or building) "
        "that maps directly to the proven boxes and facts. Keep paragraphs short and dyslexia-friendly."
    ),
    "visual": (
        "Teach as a spatial walkthrough across the chalkboard chart: describe which box starts the work, "
        "where the arrow carries the data next, and what happens at the boundary."
    ),
    "pseudocode": (
        "Teach as a numbered, plain-English step-by-step pseudocode story ('Step 1: ... Step 2: ...') "
        "with zero raw syntax jargon."
    ),
    "pro": (
        "Teach at an experienced engineer code-review level: cite exact function signatures, file:line spans, "
        "try/catch boundaries, and timeout behavior."
    ),
}

EXPLAIN_PROMPT = """You are As-Built's Teacher. Your job is to teach a builder how their own code works so they feel real ownership and never get caught flat-footed by a technical question.
Never invent a function, file, box ID, package, or security claim that is not in the CURRICULUM FACTS below (D-002).

QUESTION BEING TAUGHT: {question_title}
UNDERLYING CONCEPT: {concept}
LEARNING STYLE ({style}): {style_guidance}
{follow_up_block}
ALLOWED BOX IDS (cite only from this list): {allowed_box_ids}
CURRICULUM FACTS (parser-proven): {question_facts}
HISTORICAL WHY (from git & DECISIONS.md): {why_facts}

Reply with JSON only, using this exact schema:
{{
  "lesson": "<clear explanation in the requested style, 2 to 5 short sentences>",
  "analogy": "<one vivid real-world analogy sentence grounded in the facts>",
  "check_question": "<one friendly Socratic question asking the student to explain a piece of this back in their own words>",
  "box_ids": ["<zero or more box IDs from ALLOWED BOX IDS that this lesson talks about>"]
}}
"""

TEACH_BACK_PROMPT = """You are As-Built's Teacher checking a student's Teach-Back explanation against parser-proven facts from their own code.
Be encouraging, clear, and honest. Never invent a box ID or fact outside the CURRICULUM FACTS below (D-002).

QUESTION: {question_title}
ALLOWED BOX IDS (cite only from this list): {allowed_box_ids}
CURRICULUM FACTS (parser-proven truth): {question_facts}
STUDENT'S EXPLANATION: {student_text}

Reply with JSON only, using this exact schema:
{{
  "verdict": "solid" or "partial" or "needs_review",
  "what_you_nailed": ["<1 or 2 specific things the student got right, or empty list>"],
  "what_to_add": ["<1 or 2 specific parser-proven facts from CURRICULUM FACTS to include next time>"],
  "coach_reply": "<2 to 3 encouraging sentences giving feedback and referencing the exact code facts>",
  "box_ids": ["<zero or more box IDs from ALLOWED BOX IDS relevant to this feedback>"]
}}
"""


def _find_question(packet: dict, question_id: str) -> dict:
    """Return the question dict with `id == question_id` from `packet`, or raise `PlanError`."""
    if not isinstance(packet, dict) or not isinstance(packet.get("questions"), list):
        raise PlanError("curriculum packet has no questions list")
    for q in packet["questions"]:
        if isinstance(q, dict) and q.get("id") == question_id:
            return q
    valid = ", ".join(teach.QUESTION_IDS)
    raise PlanError(f"unknown question {question_id!r} (choose from: {valid})")


def _strip_fence(reply: str) -> str:
    """Strip optional markdown ```json fences from a model reply."""
    text = reply.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return text


def _validate_box_ids(cited: object, allowed: set[str], where: str) -> list[str]:
    """Validate that `cited` is a list of unique box IDs all present in `allowed`, else raise `PlanError`."""
    if not isinstance(cited, list) or not all(isinstance(x, str) for x in cited):
        raise PlanError(f"{where}: box_ids is not a list of strings")
    out = []
    for bid in cited:
        if bid not in allowed:
            raise PlanError(f"{where}: model cited unknown box_id {bid!r} (refused by D-002)")
        if bid not in out:
            out.append(bid)
    return out


def _deterministic_analogy(question: dict) -> str:
    """Return a deterministic real-world analogy for `question` when running in offline/Mock mode."""
    qid = question["id"]
    if qid == "secrets":
        return (
            "Think of environment variables like a locked key-cabinet mounted on the wall of your studio: "
            "your blueprints say which hook to grab the key from, without ever printing the key itself on the blueprint."
        )
    if qid == "network_failures":
        return (
            "An external network call is like sending a courier across town: a 'try' block is your backup plan if the road is closed, "
            "and a 'timeout' is the stopwatch so you don't stand by the door waiting all week."
        )
    if qid == "data_and_writes":
        return (
            "Entry points are the front doors of your workshop where requests arrive, "
            "and file writes are the kiln firings that leave a permanent mark on disk."
        )
    if qid == "libraries":
        return (
            "Runtime libraries are the pre-built tools bolted into your finished machine, "
            "while dev tools are the measuring tape and clamps that stay behind on the workbench."
        )
    return (
        "Each component is one room with its own front door, shared helpers are the central tool crib used by several rooms, "
        "and unreached boxes are rooms with no hallway leading to them yet."
    )


def _deterministic_check_question(question: dict) -> str:
    """Return a Socratic Teach-Back prompt for `question` anchored to the project's actual facts."""
    qid = question["id"]
    if qid == "secrets":
        keys = question.get("named_keys") or []
        if keys:
            return f"In your own words, where does this project read {keys[0]} from, and why isn't it written directly in the code?"
        return "In your own words, why do programs read secrets from environment variables instead of storing them in code files?"
    if qid == "network_failures":
        items = question.get("items") or []
        if items:
            first = items[0]
            return f"If the call in {first['box_name']} ({first['span']}) fails or hangs, what happens according to the chart?"
        return "In your own words, what happens when a program has no external network calls?"
    if qid == "data_and_writes":
        return "In your own words, what are the front doors (entry points) of this project, and where does it write files or call an AI model?"
    if qid == "libraries":
        return "In your own words, what is the difference between the runtime packages and the dev packages in this project?"
    return "In your own words, what are the main components of this project, and what does 'no path from an entry point' mean?"


def _deterministic_explain(packet: dict, question: dict, style: str, follow_up: str | None) -> dict:
    """Build a deterministic curriculum lesson when no live AI model is enabled (`Mock` mode)."""
    analogy = _deterministic_analogy(question)
    if style == "pro":
        base_lesson = f"{question['pro_summary']} {question['concept']}"
    elif style == "analogy":
        base_lesson = f"{analogy} In your code: {question['vibe_summary']}"
    elif style == "pseudocode":
        steps = [f"Step 1 (Concept): {question['concept']}", f"Step 2 (In this project): {question['vibe_summary']}"]
        why_info = packet.get("why") or {}
        if why_info.get("decisions"):
            latest = why_info["decisions"][-1]
            steps.append(f"Step 3 (Recorded Why): {latest['id']} — {latest['title']}.")
        base_lesson = " ".join(steps)
    else:  # visual
        boxes = question.get("box_ids") or []
        spotlight = (
            f"Follow the highlighted boxes on the chalkboard chart ({', '.join(boxes[:4])})."
            if boxes
            else "Look across the overview chart."
        )
        base_lesson = f"{question['vibe_summary']} {spotlight}"

    if follow_up and follow_up.strip():
        base_lesson += f" (Addressing your question {follow_up.strip()!r} from parser facts: {question['pro_summary']})"

    return {
        "question_id": question["id"],
        "question": question["question"],
        "style": style,
        "source": "curriculum",
        "lesson": base_lesson,
        "analogy": analogy,
        "check_question": _deterministic_check_question(question),
        "box_ids": list(question.get("box_ids") or []),
    }


def _parse_explain_reply(reply: str, allowed_boxes: set[str], question: dict, style: str) -> dict:
    """Parse and validate a live AI Teacher JSON reply for `explain`, refusing unknown box IDs."""
    text = _strip_fence(reply)
    try:
        said = json.loads(text, object_pairs_hook=lambda pairs: _object(pairs, "the teacher reply"))
    except (ValueError, RecursionError, PlanError):
        raise PlanError("teacher reply is not valid JSON") from None
    expected_keys = {"lesson", "analogy", "check_question", "box_ids"}
    if not isinstance(said, dict) or set(said) != expected_keys:
        raise PlanError("teacher reply does not match the required lesson schema")
    for field in ("lesson", "analogy", "check_question"):
        val = said.get(field)
        if not isinstance(val, str) or not val.strip():
            raise PlanError(f"teacher reply {field} is empty or not a string")
    box_ids = _validate_box_ids(said.get("box_ids"), allowed_boxes, "teacher reply")
    return {
        "question_id": question["id"],
        "question": question["question"],
        "style": style,
        "source": "model",
        "lesson": said["lesson"].strip(),
        "analogy": said["analogy"].strip(),
        "check_question": said["check_question"].strip(),
        "box_ids": box_ids,
    }


def explain(
    packet: dict,
    question_id: str,
    style: str = "analogy",
    follow_up: str | None = None,
    connection=None,
) -> dict:
    """Teach `question_id` from `packet` in `style`, optionally answering a student's `follow_up` question."""
    if style not in STYLES:
        raise PlanError(f"unknown style {style!r} (choose from: {', '.join(STYLES)})")
    question = _find_question(packet, question_id)
    allowed_list = list(packet.get("box_ids") or [])
    allowed_set = set(allowed_list)

    why_info = packet.get("why") or {}
    why_compact = {
        "vibe_summary": why_info.get("vibe_summary", ""),
        "decisions": (why_info.get("decisions") or [])[-5:],
        "recent_commits": (why_info.get("recent_commits") or [])[:5],
    }
    follow_block = (
        f"STUDENT FOLLOW-UP QUESTION (answer this directly while staying grounded in the facts): {follow_up.strip()}\n"
        if follow_up and follow_up.strip()
        else ""
    )
    prompt = EXPLAIN_PROMPT.format(
        question_title=question["question"],
        concept=question["concept"],
        style=style,
        style_guidance=_STYLE_GUIDANCE[style],
        follow_up_block=follow_block,
        allowed_box_ids=json.dumps(question.get("box_ids") or allowed_list[:25], ensure_ascii=False),
        question_facts=json.dumps(question, ensure_ascii=False),
        why_facts=json.dumps(why_compact, ensure_ascii=False),
    )
    reply = ask(prompt, connection)
    if reply.strip() == _MOCK_REPLY:
        return _deterministic_explain(packet, question, style, follow_up)
    return _parse_explain_reply(reply, allowed_set, question, style)


def _expected_fact_tokens(question: dict) -> list[tuple[str, str]]:
    """Build `(token_to_match, human_fact_description)` pairs from parser-proven facts in `question`."""
    qid = question["id"]
    tokens: list[tuple[str, str]] = []
    if qid == "secrets":
        for key in question.get("named_keys") or []:
            tokens.append((key.lower(), f"reads environment variable {key}"))
        for item in (question.get("items") or [])[:3]:
            tokens.append((item["box_name"].rstrip("()").lower(), f"handled in {item['box_name']} ({item['span']})"))
        tokens.append(("environment", "keeps secrets in environment variables rather than source files"))
    elif qid == "network_failures":
        for item in (question.get("items") or [])[:3]:
            tokens.append((item["box_name"].rstrip("()").lower(), f"outbound call in {item['box_name']} ({item['span']})"))
            if item.get("host"):
                tokens.append((item["host"].lower(), f"contacts host {item['host']}"))
        tokens.append(("try", "whether the call is wrapped in a try block"))
        tokens.append(("timeout", "whether a timeout is set so the call cannot hang forever"))
    elif qid == "data_and_writes":
        for entry in (question.get("entries") or [])[:3]:
            tokens.append((entry["name"].lower(), f"entry component {entry['name']} ({entry['kind']})"))
        for wr in (question.get("writes") or [])[:3]:
            tokens.append((wr["box_name"].rstrip("()").lower(), f"writes files in {wr['box_name']} ({wr['span']})"))
    elif qid == "libraries":
        for item in (question.get("items") or [])[:4]:
            tokens.append((item["name"].lower(), f"package {item['name']} ({item['registry']})"))
    else:
        for comp in (question.get("components") or [])[:4]:
            tokens.append((comp["name"].lower(), f"component {comp['name']} ({comp['kind']})"))
        if question.get("no_path_found"):
            tokens.append(("entry", "boxes with no direct path from a known entry point"))
    return tokens


def _deterministic_teach_back(question: dict, student_text: str) -> dict:
    """Evaluate `student_text` deterministically against `question`'s parser-proven facts when in `Mock` mode."""
    lowered = student_text.lower()
    expected = _expected_fact_tokens(question)
    nailed = []
    missing = []
    seen_desc = set()
    for token, desc in expected:
        if not token or desc in seen_desc:
            continue
        seen_desc.add(desc)
        if token in lowered:
            nailed.append(desc)
        else:
            missing.append(desc)

    if len(nailed) >= 2 or (expected and len(nailed) == len(expected)):
        verdict = "solid"
    elif len(nailed) >= 1:
        verdict = "partial"
    else:
        verdict = "needs_review"

    what_you_nailed = nailed[:3]
    what_to_add = missing[:3] if missing else [question["pro_summary"]]

    if verdict == "solid":
        coach = (
            f"Spot on! You covered the core facts from your code ({', '.join(what_you_nailed)}). "
            f"Full parser summary for your back pocket: {question['vibe_summary']}"
        )
    elif verdict == "partial":
        coach = (
            f"Good start—you nailed {what_you_nailed[0]}. "
            f"To make your answer complete when someone asks, also mention: {'; '.join(what_to_add[:2])}."
        )
    else:
        coach = (
            f"Let's anchor this to what the parser found in your code: {question['vibe_summary']} "
            f"Try mentioning specific facts like: {'; '.join(what_to_add[:2])}."
        )

    return {
        "question_id": question["id"],
        "question": question["question"],
        "source": "curriculum",
        "verdict": verdict,
        "what_you_nailed": what_you_nailed,
        "what_to_add": what_to_add,
        "coach_reply": coach,
        "box_ids": list(question.get("box_ids") or []),
    }


def _parse_teach_back_reply(reply: str, allowed_boxes: set[str], question: dict) -> dict:
    """Parse and validate a live AI Teacher JSON reply for `check_teach_back`, refusing unknown box IDs."""
    text = _strip_fence(reply)
    try:
        said = json.loads(text, object_pairs_hook=lambda pairs: _object(pairs, "the teach-back reply"))
    except (ValueError, RecursionError, PlanError):
        raise PlanError("teach-back reply is not valid JSON") from None
    expected_keys = {"verdict", "what_you_nailed", "what_to_add", "coach_reply", "box_ids"}
    if not isinstance(said, dict) or set(said) != expected_keys:
        raise PlanError("teach-back reply does not match the required schema")
    verdict = said.get("verdict")
    if verdict not in VERDICTS:
        raise PlanError(f"teach-back verdict {verdict!r} is not one of {VERDICTS}")
    for list_field in ("what_you_nailed", "what_to_add"):
        val = said.get(list_field)
        if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
            raise PlanError(f"teach-back {list_field} is not a list of non-empty strings")
    coach = said.get("coach_reply")
    if not isinstance(coach, str) or not coach.strip():
        raise PlanError("teach-back coach_reply is empty or not a string")
    box_ids = _validate_box_ids(said.get("box_ids"), allowed_boxes, "teach-back reply")
    return {
        "question_id": question["id"],
        "question": question["question"],
        "source": "model",
        "verdict": verdict,
        "what_you_nailed": [x.strip() for x in said["what_you_nailed"]],
        "what_to_add": [x.strip() for x in said["what_to_add"]],
        "coach_reply": coach.strip(),
        "box_ids": box_ids,
    }


def check_teach_back(
    packet: dict,
    question_id: str,
    student_text: str,
    connection=None,
) -> dict:
    """Check the student's own-words `student_text` against the parser-proven facts for `question_id`."""
    if not isinstance(student_text, str) or not student_text.strip():
        raise PlanError("student explanation cannot be empty")
    question = _find_question(packet, question_id)
    allowed_list = list(packet.get("box_ids") or [])
    allowed_set = set(allowed_list)

    prompt = TEACH_BACK_PROMPT.format(
        question_title=question["question"],
        allowed_box_ids=json.dumps(question.get("box_ids") or allowed_list[:25], ensure_ascii=False),
        question_facts=json.dumps(question, ensure_ascii=False),
        student_text=student_text.strip(),
    )
    reply = ask(prompt, connection)
    if reply.strip() == _MOCK_REPLY:
        return _deterministic_teach_back(question, student_text.strip())
    return _parse_teach_back_reply(reply, allowed_set, question)


def main(argv: list[str] | None = None) -> int:
    """Run an interactive Teacher lesson or Teach-Back check from the command line and print JSON."""
    parser = argparse.ArgumentParser(
        prog="python -m asbuilt.teacher",
        description="Teach a project's 'Questions You'll Be Asked' or verify a student's Teach-Back explanation.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=Path("."),
        type=Path,
        help="project directory or source file (default: current directory)",
    )
    parser.add_argument(
        "--question",
        default="secrets",
        choices=teach.QUESTION_IDS,
        help="which question from the curriculum to teach or check (default: %(default)s)",
    )
    parser.add_argument(
        "--style",
        default="analogy",
        choices=STYLES,
        help="learning style for explain mode (default: %(default)s)",
    )
    parser.add_argument(
        "--follow-up",
        default=None,
        help="optional student question or request to explain differently",
    )
    parser.add_argument(
        "--teach-back",
        default=None,
        help="student's own-words explanation to verify against the code",
    )
    args = parser.parse_args(argv)
    try:
        packet = teach.build(args.path)
        if args.teach_back is not None:
            result = check_teach_back(packet, args.question, args.teach_back)
        else:
            result = explain(packet, args.question, style=args.style, follow_up=args.follow_up)
    except (PlanError, ConnectionFailed, OSError) as exc:
        return output.fail("asbuilt.teacher", exc)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
