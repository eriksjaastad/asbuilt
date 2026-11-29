"""One plan from two ELK plans: each box and arrow marked "planned" (the same parent and
label, and the same note when the built box has one; or the same ends, and the same label
when the built arrow has one), "changed" (in both, one of those differs), "added" (only
built) or "dropped" (only planned), with an empty "why". A note or an arrow label that is
only on the plan is not a change: the built side has no caption to differ. Built's keep
their place; a dropped box goes under its planned parent, a dropped arrow on the top box,
joining its planned ends.

python -m meet_your_code.compare PLANNED BUILT OUT writes that plan to OUT, and `meet-your-code OUT` draws each
mark with its tag, dash and hue (MARKS in page/shapes.js)."""

import argparse
import json
import math
import sys
from pathlib import Path

from meet_your_code import output
from meet_your_code.plan import parse, read_bytes
from meet_your_code.state import PlanError


def _q(text):
    """Quote `text` as compact JSON so refusal messages match prepare.js's JSON.stringify output."""
    return json.dumps(text, ensure_ascii=False, separators=(",", ":"))


def _above_zero(v):
    """True when `v` is a finite int or float strictly greater than 0 (excluding booleans)."""
    return (
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
        and v > 0
    )


def _refuse_unwritable(plan, name):
    """Raise a PlanError if `plan` contains non-finite floats or lone UTF-16 surrogates."""
    todo = [(plan, "plan")]
    while todo:
        item, where = todo.pop()
        if isinstance(item, dict):
            todo += [(v, f"{where}.{k}") for k, v in item.items()]
        elif isinstance(item, list):
            todo += [(v, f"{where}[{i}]") for i, v in enumerate(item)]
        elif isinstance(item, float) and not math.isfinite(item):
            raise PlanError(f"{name}: {where}: is not a finite number")
        elif isinstance(item, str) and any(0xD800 <= ord(c) <= 0xDFFF for c in item):
            raise PlanError(f"{name}: {where}: holds text that is not Unicode")


def check(plan, name):
    """A PlanError "NAME: " plus prepare.js's own message when the page would refuse `plan` for
    what compare reads (boxes, ids, children, edges, labels, arrow ends, sizes), in prepare.js's
    order. Non-finite numbers and lone surrogates are refused too (shared writer cannot write them)."""
    ids, arrows, todo = set(), [], [(plan, "plan")]
    while todo:  # a stack, not recursion: kids go on reversed so the first is first
        box, where = todo.pop()
        if not isinstance(box, dict):
            raise PlanError(f"{name}: {where}: is not an object")
        at = f"box {_q(i)} at {where}" if isinstance(i := box.get("id"), str) else where
        for key in ("children", "edges"):
            if not isinstance(box.get(key, []), list):
                raise PlanError(f"{name}: {at}: {key} is not a list")
        for item in [box, *box.get("edges", [])]:
            bid = item.get("id") if isinstance(item, dict) else None
            if not isinstance(bid, str):
                kind = "has an id that" if item is box else "has an arrow whose id"
                raise PlanError(f"{name}: {at}: {kind} is not text")
            if bid in ids:
                raise PlanError(f"{name}: {at}: id {_q(bid)} is used twice")
            labels = item.get("labels", [])
            if not isinstance(labels, list) or not all(
                isinstance(x, dict) and isinstance(x.get("text"), str) for x in labels
            ):
                who = "has" if item is box else f"has an arrow {_q(bid)} with"
                bad = 'labels that are not a list like [{"text": "..."}]'
                raise PlanError(f"{name}: {at}: {who} {bad}")
            ids.add(bid)
        for key in ("width", "height"):  # prepare.js: omit or a finite number above 0
            if key in box and not _above_zero(box[key]):
                raise PlanError(f"{name}: {at}: {key} is not a number above 0")
        arrows += box.get("edges", [])
        kids = list(enumerate(box.get("children", [])))
        todo += [(kid, f"{where}.children[{i}]") for i, kid in reversed(kids)]
    if not plan.get("children"):  # prepare.js takes "children": [] as a leaf
        raise PlanError(f"{name}: plan: has no boxes")
    boxes = ids - {plan["id"]} - {a["id"] for a in arrows}  # what an arrow may join
    shown = _shown(plan)
    for a in arrows:
        for key, end in [("sources", "source"), ("targets", "target")]:
            ends, at = a.get(key), f"{name}: arrow {_q(a['id'])}"
            if not isinstance(ends, list) or len(ends) != 1:
                raise PlanError(f"{at}: {key} must be a list of one box id")
            if not isinstance(ends[0], str) or ends[0] not in boxes:
                raise PlanError(f"{at}: {end} {_q(ends[0])} is not a box in the plan")
        source, target = a["sources"][0], a["targets"][0]
        if _holds(shown, source, target):
            raise PlanError(
                f"{at}: runs from {_q(source)} to {_q(target)}, which it holds: "
                f"start it from a box inside {_q(source)}"
            )
    _refuse_unwritable(plan, name)


def _holds(shown, box, inner):
    """Whether `box` holds `inner` at any depth; `shown` is _shown's."""
    at = shown[inner][0]
    while at is not None and at != box:
        at = shown[at][0]
    return at == box


def _shown(plan):
    """{id: (parent id or None, label, note, box)} for each box under the root, parents first;
    label and note as layout.js draws them: first label's text or the id, second's or none."""
    found, todo = {}, [(plan, None)]
    for box, at in todo:  # grows as it goes: each box's children are looked at once
        for kid in box.get("children", []):
            texts = [label["text"] for label in kid.get("labels", [])]
            label, note = (texts + [kid["id"], ""])[0], (texts[1:] + [""])[0]
            found[kid["id"]] = (at, label, note, kid)
            todo.append((kid, kid["id"]))
    return found


def _drawn(plan):
    """{id: (source, target, label, arrow)} for each arrow, as prepare.js draws it wherever it
    sits: from its one source to its one target, with its first label's text or none."""
    found, todo = {}, [plan]
    for box in todo:
        todo += box.get("children", [])
        for a in box.get("edges", []):
            label = ([x["text"] for x in a.get("labels", [])] + [""])[0]
            found[a["id"]] = (a["sources"][0], a["targets"][0], label, a)
    return found


def _stable(bid):
    """`shop.py:load:12` and `shop.py:load` are the same box, and so are `sub/` and `sub`. A
    trailing line number is only for the code panel. A trailing slash only keeps a subfolder
    off the folder of the same name. An id with neither is already the stable key."""
    if bid.endswith("/"):
        bid = bid[:-1]
    head, sep, tail = bid.rpartition(":")
    if sep and tail.isdigit() and ":" in head:
        return head
    return bid


def _pair(old, new, short):
    """Key both maps so one item shares a key. Exact ids match first. `short(key, item)`
    pairs what is left only when that value is unique on both sides together. Order stays."""
    taken = set(old).intersection(new)
    def buckets(shown):
        found = {}
        for key, item in shown.items():
            if key in taken:
                continue
            found.setdefault(short(key, item), []).append(key)
        return found
    old_buckets, new_buckets = buckets(old), buckets(new)
    use_old = {key: key for key in old}
    use_new = {key: key for key in new}
    for key, new_keys in new_buckets.items():
        old_keys = old_buckets.get(key, [])
        # An exact match already owns this key: using it again would drop that box.
        if key in taken or len(new_keys) != 1 or len(old_keys) != 1:
            continue
        use_old[old_keys[0]] = key
        use_new[new_keys[0]] = key
    def apply(shown, use):
        return {use[key]: item for key, item in shown.items()}
    return apply(old, use_old), apply(new, use_new)


def _mark(key, old, new, ends=None, at=None):
    """For a key of `new`: "added", or by what the page draws "planned" or "changed".

    A box is parent, label, note. The parent is compared through `at`, the paired key, so a
    plan's `sub` and the built `sub/` are the same parent. An empty note on the built box is
    not a change: the plan's caption is not drawn there. A note the built box does have must
    match. An arrow is its ends, through `ends` when given, then its label. An empty label on
    the built arrow is not a change. A label it does have must match."""
    if key not in old:
        return "added"
    before, after = old[key], new[key]
    if before[:-1] == after[:-1]:
        return "planned"
    if "sources" in after[-1]:
        same = (
            ends is not None
            and ends(before[0]) == ends(after[0])
            and ends(before[1]) == ends(after[1])
        )
        if same and (before[2] == after[2] or after[2] == ""):
            return "planned"
        return "changed"

    def parent(pid):
        if pid is None or at is None:
            return pid
        return at.get(pid, _stable(pid))

    if parent(before[0]) == parent(after[0]) and before[1] == after[1]:
        if before[2] == after[2] or after[2] == "":
            return "planned"
    return "changed"


def _marked(item, mark):
    """Return a copy of box or arrow `item` with `asbuilt.mark` set to `mark` and an empty `why`."""
    prev = item.get("asbuilt") if isinstance(item.get("asbuilt"), dict) else {}
    return {**item, "asbuilt": {**prev, "mark": mark, "why": ""}}


def compare(planned, built):
    """Built with every box and arrow marked, plus the planned ones it lacks. Inputs are not
    changed. Both must be plans the page accepts (prepare.js), so ids are unique text in each."""
    old, new = _pair(_shown(planned), _shown(built), lambda key, item: _stable(key))
    root = {**built, "children": []}
    placed = {None: root}  # a loop, not recursion: parents come first in _shown
    # A matched plan id may differ from the built id (the line number). Placement and a
    # dropped arrow's ends use the id that is actually in the output.
    at = {}
    for source in (old, new):  # a planned id and its built id (with the line) share a key
        for key, item in source.items():
            at[item[3]["id"]] = key
    built_of = {old[key][3]["id"]: new[key][3]["id"] for key in old if key in new}
    # Arrows match by those paired ends, not by their own ids. The label is compared after.
    def end(box_id):
        return at.get(box_id, _stable(box_id))

    was, now = _pair(
        _drawn(planned),
        _drawn(built),
        lambda key, item: (end(item[0]), end(item[1])),
    )
    arrow_at = {item[3]["id"]: key for key, item in now.items()}
    built_arrows = set(arrow_at)  # the ids, not the (source, target) pairing keys
    built_box_ids = {item[3]["id"] for item in new.values()} | {built["id"]}

    def put(bid, parent, box, mark):
        placed[bid] = _marked({k: v for k, v in box.items() if k != "children"}, mark)
        placed.get(at.get(parent, parent), root).setdefault("children", []).append(placed[bid])

    for bid, (parent, *_, box) in new.items():
        put(bid, parent, box, _mark(bid, old, new, at=at))
    for box in [root, *map(placed.get, new)]:  # copies: built's arrows stay as they are
        if "edges" in box:
            box["edges"] = [_marked(a, _mark(arrow_at[a["id"]], was, now, end)) for a in box["edges"]]
    for bid, (parent, *_, box) in old.items():
        if bid not in new:
            if (
                bid == built["id"]
            ):  # dropping it would leave it unmarked and move its children
                raise ValueError(f'box "{bid}" was planned; built has it as its top')
            if bid in built_arrows:  # prepare.js refuses an id used twice
                raise ValueError(f'box "{bid}" was planned; built has an arrow "{bid}"')
            put(bid, parent, {k: v for k, v in box.items() if k != "edges"}, "dropped")
    for aid, (*_, arrow) in was.items():
        if aid not in now:  # its ends are built boxes or dropped ones put back
            if aid in built_box_ids:
                raise ValueError(f'arrow "{aid}" was planned; built has a box "{aid}"')
            source, target = arrow["sources"][0], arrow["targets"][0]
            arrow = {
                **arrow,
                "sources": [built_of.get(source, source)],
                "targets": [built_of.get(target, target)],
            }
            root.setdefault("edges", []).append(_marked(arrow, "dropped"))
    return root


def main(argv=None):
    """Exit 0 with OUT written, or 2 with one line naming the file and why, and nothing written."""
    parser = argparse.ArgumentParser(prog="python -m meet_your_code.compare")
    parser.add_argument("planned", type=Path, help="the planned chart's plan file")
    parser.add_argument("built", type=Path, help="the built chart's plan file")
    parser.add_argument("out", type=Path, help="where the marked plan is written")
    args = parser.parse_args(argv)
    try:
        plans = []
        for path, arg in [(args.planned, "PLANNED"), (args.built, "BUILT")]:
            try:  # samefile raises when a path cannot be statted (PermissionError on 3.12)
                same = args.out.exists() and path.exists() and args.out.samefile(path)
            except OSError as exc:
                why = exc.strerror or type(exc).__name__
                raise PlanError(f"{path.name} cannot be read: {why}") from None
            if same:
                raise PlanError(f"{args.out.name}: OUT is {arg}; inputs are only read")
            plans.append(parse(read_bytes(path), path.name))
            check(plans[-1], path.name)
        try:
            out = compare(*plans)
        except ValueError as exc:
            raise PlanError(f"{args.built.name}: {exc}") from None
        output.write_atomic(args.out, output.plan_bytes(out, args.out.name))
    except PlanError as exc:
        return output.fail("meet_your_code.compare", exc)
    return 0


if __name__ == "__main__":
    sys.exit(main())
