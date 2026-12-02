"""Notes beside the code (#8806): "common pattern" and "tricky part" callouts for one box's lines.

Each note is proven by the syntax tree alone (D-002): the same construct always gets the same
words, so a reader meets each pattern explained the same way every time it appears. A note
claims only what the language itself guarantees; anything that would need to know what a name
refers to at run time is left unsaid. Where the code touches the outside world (network, the
environment, typed input) comes from security.py's facts, which carry their own line.

A note is {"line": n, "kind": "pattern" | "tricky", "name": short title, "text": one or two sentences},
plus "code" (that line's source) when the box does not show the line (see `fit`).
"""

import ast

_PY_COMPREHENSION = {
    ast.ListComp: "[x for x in items] builds a new list by running a loop inside the brackets, in one expression.",
    ast.SetComp: "{x for x in items} builds a new set (no duplicates) by running a loop inside the braces.",
    ast.DictComp: "{k: v for ...} builds a new dictionary by running a loop inside the braces.",
    ast.GeneratorExp: "(x for x in items) makes the values one at a time, only as something asks for the next one.",
}
_PY_TEXT = {
    "with": (
        "with block",
        "with runs a setup step now and promises a matching exit step: when the block ends, even because "
        "of an error, Python runs the exit step (for a file, that closes it).",
    ),
    "try": (
        "try / except",
        "If code inside try raises an error that one of the excepts below names, Python runs that except "
        "block instead of passing the error up to whoever called this code.",
    ),
    "finally": ("try / finally", "The finally block below runs whether or not an error happened in the try."),
    "try_star": (
        "try / except*",
        "except* handles an error group: each except* takes the errors in the group that it names, "
        "and any errors no except* names still go up to whoever called this code.",
    ),
    "decorator": (
        "decorator",
        "The @ line wraps the definition below it: when Python reaches the definition, it hands the "
        "function or class to {name} and keeps whatever comes back under the same name.",
    ),
    "guard": (
        "guard clause",
        "If this condition holds, the function leaves right here ({how}), so the lines after it only run "
        "when the condition does not hold.",
    ),
    "await": ("await", "await pauses this function until the awaited work finishes; meanwhile other tasks can run."),
    "yield": (
        "generator (yield)",
        "yield makes the function it sits in a generator: it hands back one value, pauses here, and "
        "carries on only when the next value is asked for.",
    ),
    "yield_from": (
        "generator (yield from)",
        "yield from makes the function it sits in a generator and hands over to another iterable: each value "
        "that iterable produces is passed straight out, one at a time, until it runs out.",
    ),
    "lambda": ("lambda", "lambda makes a small function with no name, written as one expression."),
    "star": (
        "flexible arguments",
        "{what}",
    ),
    "raise_from": (
        "raise ... from",
        "raise ... from keeps the original error attached as the cause, so the error report shows both.",
    ),
    "raise_from_none": (
        "raise ... from None",
        "raise ... from None hides the original error: the error report shows only this new one.",
    ),
    "walrus": ("walrus :=", "name := value stores the value in name and uses it in the same expression."),
    "while_true": (
        "endless loop",
        "while True has no end condition of its own: the loop runs until a break, return or error inside it stops it.",
    ),
}
_PY_TRICKY = {
    "mutable_default": (
        "shared default value",
        "This default {shown} is made once, when the function is defined, and every call shares it: "
        "if the function changes it, the change is still there on the next call.",
    ),
    "silent_except": (
        "error ignored",
        "This except does nothing with the error: the program carries on as if nothing went wrong, and nobody is told.",
    ),
    "bare_except": (
        "catches everything",
        "{shown} catches every error, even Ctrl+C and a request to exit, so an unexpected bug lands here too.",
    ),
    "broad_except": (
        "catches almost everything",
        "except {name} catches almost every error, not only the one this code expects, so an unexpected bug lands here too.",
    ),
    "global": (
        "changes a shared name",
        "{word} {names} lets this function replace {names} outside itself: other code that reads {names} afterwards sees the new value.",
    ),
}


def _note(notes, line, kind, key, table, **fill):
    """Append one note from `table[key]`, its words filled in, unless that line already has it."""
    name, text = table[key]
    if fill:  # only a template with blanks: some texts show braces as code
        name, text = name.format(**fill), text.format(**fill)
    note = {"line": line, "kind": kind, "name": name, "text": text}
    if not any(n["line"] == line and n["name"] == note["name"] for n in notes):
        notes.append(note)


def _short(source, node, most=40):
    """The source of `node` on one line, cut to `most` characters. Sliced from the text, never
    rebuilt from the tree: ast.unparse recurses, and a long valid expression would overflow it."""
    text = " ".join((ast.get_source_segment(source, node) or "").split())
    return text if len(text) <= most else text[: most - 1] + "…"


def _empty(body):
    """True when a block does nothing: only `pass` or `...`."""
    return all(
        isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and s.value.value is Ellipsis)
        for s in body
    )


def _function(fn, notes, source):
    """Notes on a def line and its body's top level: decorators, flexible arguments, defaults, guards."""
    args = fn.args
    star = []
    if args.vararg:
        star.append(f"*{args.vararg.arg} collects any extra positional arguments into a tuple")
    if args.kwarg:
        star.append(f"**{args.kwarg.arg} collects any extra named arguments into a dictionary")
    if star:
        _note(notes, fn.lineno, "pattern", "star", _PY_TEXT, what="; ".join(star) + ".")
    for default in [*args.defaults, *(d for d in args.kw_defaults if d is not None)]:
        if isinstance(default, (ast.List, ast.Dict, ast.Set)):
            _note(notes, default.lineno, "tricky", "mutable_default", _PY_TRICKY, shown=_short(source, default, 20))
    for stmt in fn.body[:-1]:  # the last statement has nothing after it to skip
        if isinstance(stmt, ast.If) and not stmt.orelse and isinstance(stmt.body[-1], (ast.Return, ast.Raise)):
            how = "return" if isinstance(stmt.body[-1], ast.Return) else "it raises an error"
            _note(notes, stmt.lineno, "pattern", "guard", _PY_TEXT, how=how)


_BROAD = ("Exception", "BaseException")


def _handler(handler, notes, shadowed_names):
    """Notes on one plain except clause: how much it catches, and whether it drops the error."""
    if handler.type is None:
        _note(notes, handler.lineno, "tricky", "bare_except", _PY_TRICKY, shown="A bare except:")
    elif isinstance(handler.type, ast.Name) and handler.type.id in _BROAD and handler.type.id not in shadowed_names:
        if handler.type.id == "BaseException":
            _note(notes, handler.lineno, "tricky", "bare_except", _PY_TRICKY, shown="except BaseException")
        else:
            _note(notes, handler.lineno, "tricky", "broad_except", _PY_TRICKY, name="Exception")
    if _empty(handler.body):
        _note(notes, handler.lineno, "tricky", "silent_except", _PY_TRICKY)


def shadowed(tree):
    """The built-in exception names `_BROAD` that this module binds itself anywhere (an import, a def or
    class, an assignment, a parameter, an `as`): there, `except Exception` may not mean the built-in."""
    found = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names = [node.id]
        elif isinstance(node, ast.alias):  # `import *` may bring in either name
            names = list(_BROAD) if node.name == "*" else [node.asname or node.name.split(".")[0]]
        elif isinstance(node, ast.arg):
            names = [node.arg]
        elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name:
            names = [node.name]
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            names = node.names
        found.update(n for n in names if n in _BROAD)
    return found


def python(definition, source, shadowed_names=frozenset()):
    """The notes for one top-level `ast` function or class definition of the module `source`, by line,
    tricky parts first on a line. `shadowed_names`: see `shadowed`."""
    notes = []
    for node in ast.walk(definition):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for deco in node.decorator_list:
                _note(notes, deco.lineno, "pattern", "decorator", _PY_TEXT, name=_short(source, deco))
            if not isinstance(node, ast.ClassDef):
                _function(node, notes, source)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            _note(notes, node.lineno, "pattern", "with", _PY_TEXT)
        elif isinstance(node, ast.TryStar):  # an except* takes only part of a group: no plain-except claims
            _note(notes, node.lineno, "pattern", "try_star", _PY_TEXT)
            if node.finalbody:
                _note(notes, node.lineno, "pattern", "finally", _PY_TEXT)
        elif isinstance(node, ast.Try):
            if node.handlers:
                _note(notes, node.lineno, "pattern", "try", _PY_TEXT)
            if node.finalbody:  # the finally keyword has no position of its own in the tree
                _note(notes, node.lineno, "pattern", "finally", _PY_TEXT)
            for handler in node.handlers:
                _handler(handler, notes, shadowed_names)
        elif type(node) in _PY_COMPREHENSION:
            _note(notes, node.lineno, "pattern", type(node).__name__, {type(node).__name__: ("comprehension", _PY_COMPREHENSION[type(node)])})
        elif isinstance(node, ast.Await):
            _note(notes, node.lineno, "pattern", "await", _PY_TEXT)
        elif isinstance(node, ast.Yield):
            _note(notes, node.lineno, "pattern", "yield", _PY_TEXT)
        elif isinstance(node, ast.YieldFrom):
            _note(notes, node.lineno, "pattern", "yield_from", _PY_TEXT)
        elif isinstance(node, ast.Lambda):
            _note(notes, node.lineno, "pattern", "lambda", _PY_TEXT)
        elif isinstance(node, ast.NamedExpr):
            _note(notes, node.lineno, "pattern", "walrus", _PY_TEXT)
        elif isinstance(node, ast.Raise) and node.cause is not None:
            none = isinstance(node.cause, ast.Constant) and node.cause.value is None
            _note(notes, node.lineno, "pattern", "raise_from_none" if none else "raise_from", _PY_TEXT)
        elif isinstance(node, ast.While) and isinstance(node.test, ast.Constant) and node.test.value is True:
            _note(notes, node.lineno, "pattern", "while_true", _PY_TEXT)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            word = "global" if isinstance(node, ast.Global) else "nonlocal"
            _note(notes, node.lineno, "tricky", "global", _PY_TRICKY, word=word, names=", ".join(node.names))
    return sorted(notes, key=lambda n: (n["line"], n["kind"] != "tricky"))


def python_definitions(tree):
    """Each top-level def or class of a parsed module, by the line of its `def`, `async def` or `class`
    keyword: tree-sitter starts the definition there too, however its decorators are written."""
    return {s.lineno: s for s in tree.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


CODE_CAP = 200  # characters of a line kept with a note the box does not show; a longer line loses the note


def fit(notes, source_lines, info):
    """The notes a box can show beside its code. A note on a line `info["text"]` shows whole stays as it
    is; one on a later line of the box carries that line's code when it is short enough to show; the
    rest are dropped. A line cut at built.CHAR_CAP is not shown whole, so a note there is dropped."""
    start, end = info["lines"]
    shown = info["text"].split("\n")
    whole = len(shown) - 1 if "cut at" in (info.get("rest") or "") else len(shown)
    kept = []
    for note in notes:
        at = note["line"] - start
        if not start <= note["line"] <= end or whole <= at < len(shown):
            continue
        if at >= len(shown):
            code = source_lines[note["line"] - 1].strip() if note["line"] <= len(source_lines) else ""
            if not code or len(code) > CODE_CAP:
                continue
            note = {**note, "code": code}
        kept.append(note)
    return kept


# JavaScript/TypeScript, from the tree-sitter node javascript.py charts (the same grammar in the browser).
_JS_TEXT = {
    "try": (
        "try / catch",
        "If code inside try throws an error, JavaScript runs the catch block instead of passing the error "
        "up to whoever called this code.",
    ),
    "finally": ("try / finally", "The finally block runs whether or not an error was thrown in the try above it."),
    "await": (
        "await",
        "await pauses this function until the awaited work finishes; meanwhile other code can run.",
    ),
    "optional": (
        "optional chaining ?.",
        "?. stops and gives undefined when the value on its left is null or undefined, instead of throwing an error.",
    ),
    "nullish": (
        "default with ??",
        "a ?? b uses b only when a is null or undefined; 0, false and empty text are kept.",
    ),
    "object_pattern": (
        "destructuring",
        "{ a, b } = value pulls the named parts out of value into variables of their own.",
    ),
    "array_pattern": (
        "destructuring",
        "[a, b] = value pulls items out of value by position into variables of their own.",
    ),
    "while_true": (
        "endless loop",
        "while (true) has no end condition of its own: the loop runs until a break, return or error inside it stops it.",
    ),
}
_JS_TRICKY = {
    "loose": (
        "loose equality {op}",
        "{op} converts types before comparing (so \"1\" == 1 is true); {strict} compares without converting.",
    ),
    "loose_null": (
        "== null",
        "x == null is true when x is null or undefined: a common shorthand, since === null would miss undefined.",
    ),
    "loose_not_null": (
        "!= null",
        "x != null is true only when x is neither null nor undefined: a common shorthand that covers both.",
    ),
    "silent_catch": (
        "error ignored",
        "This catch block is empty: the error is dropped and the code carries on as if nothing went wrong.",
    ),
    "var": (
        "var",
        "var is shared by the whole enclosing function (at the top level, the whole file), not only the block "
        "it is written in, and its name can be used above this line without an error; let and const are "
        "limited to their block.",
    ),
}


def _in_static_block(node):
    """True inside a class `static { }` block, which keeps its own var names."""
    while node is not None:
        if node.type == "class_static_block":
            return True
        node = node.parent
    return False


def _js_walk(node):
    """`node` and every node under it, in source order."""
    todo = [node]
    while todo:
        cur = todo.pop()
        yield cur
        todo.extend(reversed(cur.children))


def javascript(definition):
    """The notes for one charted JS/TS definition (a tree-sitter node), by line, tricky parts first on a line."""
    notes = []
    for node in _js_walk(definition):
        line = node.start_point[0] + 1
        kind = node.type
        if kind == "try_statement":
            if node.child_by_field_name("handler") is not None:  # try/finally alone catches nothing
                _note(notes, line, "pattern", "try", _JS_TEXT)
            fin = node.child_by_field_name("finalizer")
            if fin is not None:
                _note(notes, fin.start_point[0] + 1, "pattern", "finally", _JS_TEXT)
        elif kind == "catch_clause":
            body = node.child_by_field_name("body")
            if body is not None and all(c.type == "comment" for c in body.named_children):
                _note(notes, line, "tricky", "silent_catch", _JS_TRICKY)
        elif kind == "await_expression":
            _note(notes, line, "pattern", "await", _JS_TEXT)
        elif kind == "optional_chain":
            _note(notes, line, "pattern", "optional", _JS_TEXT)
        elif kind == "binary_expression":
            at = node.child_by_field_name("operator")
            op = at.type if at is not None else ""
            line = at.start_point[0] + 1 if at is not None else line  # the operator's line: operands may wrap
            if op == "??":
                _note(notes, line, "pattern", "nullish", _JS_TEXT)
            elif op in ("==", "!="):
                sides = (node.child_by_field_name("left"), node.child_by_field_name("right"))
                null = any(s is not None and s.type == "null" for s in sides)
                key = ("loose_null" if op == "==" else "loose_not_null") if null else "loose"
                _note(notes, line, "tricky", key, _JS_TRICKY, op=op, strict=op + "=")
        elif kind == "variable_declarator":
            name = node.child_by_field_name("name")
            if name is not None and name.type in ("object_pattern", "array_pattern"):
                _note(notes, line, "pattern", name.type, _JS_TEXT)
        elif kind == "variable_declaration" and not _in_static_block(node):  # `var`; let and const are lexical
            _note(notes, line, "tricky", "var", _JS_TRICKY)
        elif kind == "while_statement":
            cond = node.child_by_field_name("condition")
            inner = cond.named_children if cond is not None else []
            if len(inner) == 1 and inner[0].type == "true":
                _note(notes, line, "pattern", "while_true", _JS_TEXT)
    return sorted(notes, key=lambda n: (n["line"], n["kind"] != "tricky"))
