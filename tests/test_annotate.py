import re
import textwrap
import unittest
from pathlib import Path

import meet_your_code
from meet_your_code import javascript
from meet_your_code.built import python_file


def notes(source):
    """`name: [(line, kind, title)]` for each box of a Python file."""
    box = python_file("t.py", textwrap.dedent(source).encode())
    return {
        kid["labels"][0]["text"]: [(n["line"], n["kind"], n["name"]) for n in kid["meet_your_code"].get("notes", [])]
        for kid in box.get("children", [])
    }


def js_notes(source, name="t.ts"):
    """`name: [(line, kind, title)]` for each box of a JS/TS file."""
    box = javascript._file(name, textwrap.dedent(source).encode())[0]
    return {
        kid["labels"][0]["text"]: [(n["line"], n["kind"], n["name"]) for n in kid["meet_your_code"].get("notes", [])]
        for kid in box.get("children", [])
    }


# Where each note must sit: the line its construct starts on, in real code.
STARTS = {
    "guard clause": r"^\s*if\b",
    "decorator": r"^\s*@",
    "comprehension": r"[\[{(]",
    "try / except": r"^\s*try\s*:",
    "try / finally": r"^\s*(try\b|\}?\s*finally\b)",
    "with block": r"^\s*(async\s+)?with\b",
    "catches almost everything": r"^\s*except\s+Exception\b",
    "catches everything": r"^\s*except\b",
    "error ignored": r"^\s*except\b",
    "raise ... from": r"\braise\b",
    "raise ... from None": r"\braise\b",
    "lambda": r"\blambda\b",
    "flexible arguments": r"\bdef\b",
    "generator (yield)": r"\byield\b",
    "changes a shared name": r"^\s*(global|nonlocal)\b",
    "walrus :=": r":=",
    "await": r"\bawait\b",
    "endless loop": r"^\s*while True\b",
    "shared default value": r"[\[{]",
}


class PythonNotesTest(unittest.TestCase):
    def test_each_pattern_is_noted_on_the_line_it_starts(self):
        got = notes(
            """\
            import functools

            @functools.cache
            def load(path, *args, cache={}, **kw):
                global LOADED
                if not path:
                    return None
                with open(path) as f:
                    rows = [line for line in f]
                try:
                    value = int(rows[0])
                except ValueError as exc:
                    raise RuntimeError("bad") from exc
                finally:
                    pass
                while True:
                    if (n := len(rows)) > 2:
                        break
                return sorted(rows, key=lambda r: r)
            """
        )
        self.assertEqual(
            got["load()"],
            [
                (3, "pattern", "decorator"),
                (4, "tricky", "shared default value"),
                (4, "pattern", "flexible arguments"),
                (5, "tricky", "changes a shared name"),
                (6, "pattern", "guard clause"),
                (8, "pattern", "with block"),
                (9, "pattern", "comprehension"),
                (10, "pattern", "try / except"),
                (10, "pattern", "try / finally"),
                (13, "pattern", "raise ... from"),
                (16, "pattern", "endless loop"),
                (17, "pattern", "walrus :="),
                (19, "pattern", "lambda"),
            ],
        )

    def test_broad_and_silent_excepts_are_tricky_and_a_named_one_is_not(self):
        got = notes(
            """\
            def a():
                try:
                    go()
                except:
                    pass
                try:
                    go()
                except Exception:
                    log()
                try:
                    go()
                except BaseException:
                    raise
                try:
                    go()
                except KeyError:
                    log()
            """
        )
        tricky = [n for n in got["a()"] if n[1] == "tricky"]
        self.assertEqual(
            tricky,
            [(4, "tricky", "catches everything"), (4, "tricky", "error ignored"), (8, "tricky", "catches almost everything"), (12, "tricky", "catches everything")],
        )

    def test_what_is_not_proven_gets_no_note(self):
        got = notes(
            """\
            def last(x):
                if x:
                    return 1

            def branch(x):
                if x:
                    return 1
                else:
                    y = 2
                return y

            def logs(x):
                if x:
                    print(x)
                return x

            def only_finally():
                try:
                    go()
                finally:
                    stop()

            def number_loop():
                while 1:
                    go()

            def tuple_default(x=()):
                return x
            """
        )
        self.assertEqual(got["last()"], [])  # the last statement: nothing after it to skip
        self.assertEqual(got["branch()"], [])  # an else: both ways carry on
        self.assertEqual(got["logs()"], [])  # does not leave
        self.assertEqual(got["only_finally()"], [(18, "pattern", "try / finally")])  # no except to describe
        self.assertEqual(got["number_loop()"], [])
        self.assertEqual(got["tuple_default()"], [])  # a tuple cannot be changed

    def test_generators_awaits_and_methods_inside_a_class_are_noted(self):
        got = notes(
            """\
            class Feed:
                @property
                def size(self):
                    return 1

                async def pull(self, client):
                    data = await client.get("x")
                    yield data
            """
        )
        self.assertEqual(got["Feed"], [(2, "pattern", "decorator"), (7, "pattern", "await"), (8, "pattern", "generator (yield)")])

    def test_raise_from_none_says_the_original_is_hidden(self):
        box = python_file("t.py", b"def f():\n    raise ValueError('x') from None\n")
        (note,) = box["children"][0]["meet_your_code"]["notes"]
        self.assertEqual(note["name"], "raise ... from None")
        self.assertIn("hides the original error", note["text"])

    def test_a_decorator_with_arguments_is_named_whole(self):
        box = python_file("t.py", b"@app.get('/items')\ndef items():\n    return []\n")
        (note,) = box["children"][0]["meet_your_code"]["notes"]
        self.assertIn("to app.get('/items') and keeps", note["text"])

    def test_security_facts_carry_the_line_they_were_parsed_from(self):
        box = python_file("t.py", b"import os\n\n\ndef f():\n    x = 1\n    return os.environ['KEY']\n")
        (sec,) = box["children"][0]["meet_your_code"]["security"]
        self.assertEqual(sec["fact"]["line"], 6)

    def test_every_note_on_its_own_source_sits_on_its_construct(self):
        # Its own repo is real code: every note lands inside its box, on the line its construct starts.
        root = Path(meet_your_code.__file__).parent
        checked = 0
        for path in sorted(root.rglob("*.py")):
            lines = path.read_text(encoding="utf-8").split("\n")
            for kid in python_file(path.name, path.read_bytes()).get("children", []):
                info = kid["meet_your_code"]
                lo, hi = info["lines"]
                for n in info.get("notes", []):
                    checked += 1
                    self.assertTrue(lo <= n["line"] <= hi, (path.name, n))
                    self.assertRegex(lines[n["line"] - 1], STARTS[n["name"]], (path.name, n))
                for sec in info.get("security", []):
                    self.assertTrue(lo <= sec["fact"]["line"] <= hi, (path.name, sec))
        self.assertGreater(checked, 500)


    def test_review_cases_say_only_what_is_true(self):
        got = notes(
            """\
            from errors import *

            @(
                cache
            )
            def a(xs):
                try:
                    go()
                except* ValueError:
                    pass
                yield from xs

            def b():
                try:
                    go()
                except Exception:
                    pass
            """
        )
        # a multi-line decorator still finds its definition; except* is not described as a plain except
        self.assertEqual(
            got["a()"],
            [(4, "pattern", "decorator"), (7, "pattern", "try / except*"), (11, "pattern", "generator (yield from)")],
        )
        # `import *` may rebind Exception: no claim about how much it catches, but the empty block is still true
        self.assertEqual(got["b()"], [(14, "pattern", "try / except"), (16, "tricky", "error ignored")])

    def test_a_local_exception_class_gets_no_breadth_claim(self):
        got = notes("class Exception(ValueError):\n    pass\n\n\ndef f():\n    try:\n        go()\n    except Exception:\n        log()\n")
        self.assertEqual(got["f()"], [(6, "pattern", "try / except")])

    def test_a_deep_but_valid_expression_still_charts(self):
        deep = " + ".join(["1"] * 400)
        got = notes(f"@deco({deep})\ndef f(x=[{deep}]):\n    return x\n")
        self.assertEqual([n[2] for n in got["f()"]], ["decorator", "shared default value"])

    def test_a_note_past_the_kept_lines_carries_its_line_of_code(self):
        body = "".join(f"    x{i} = {i}\n" for i in range(45))
        box = python_file("t.py", f"def f(y):\n{body}    if not y:\n        return None\n    return y\n".encode())
        info = box["children"][0]["meet_your_code"]
        self.assertEqual(info["notes"], [{**info["notes"][0], "line": 47, "code": "if not y:"}])
        self.assertNotIn("if not y", info["text"])

    def test_the_words_are_fixed_for_each_pattern(self):
        box = python_file("t.py", b"async def f(x):\n    if not x:\n        return None\n    try:\n        await x\n    except KeyError:\n        pass\n    return x\n")
        texts = {n["name"]: n["text"] for n in box["children"][0]["meet_your_code"]["notes"]}
        self.assertEqual(
            texts,
            {
                "guard clause": "If this condition holds, the function leaves right here (return), so the lines after it only run when the condition does not hold.",
                "try / except": "If code inside try raises an error that one of the excepts below names, Python runs that except block instead of passing the error up to whoever called this code.",
                "await": "await pauses this function until the awaited work finishes; meanwhile other tasks can run.",
                "error ignored": "This except does nothing with the error: the program carries on as if nothing went wrong, and nobody is told.",
            },
        )


class JavaScriptNotesTest(unittest.TestCase):
    def test_try_finally_alone_is_not_called_a_catch_and_siblings_keep_their_own_notes(self):
        got = js_notes(
            "export const a = () => { try { go(); } finally { stop(); } }, b = (x) => x ?? 1;\n"
            "class C { static { var y = 1; } }\n",
            "t.js",
        )
        self.assertEqual(got["a()"], [(1, "pattern", "try / finally")])
        self.assertEqual(got["b()"], [(1, "pattern", "default with ??")])
        self.assertEqual(got["C"], [])  # a static block keeps its own var names

    def test_each_pattern_is_noted_on_the_line_it_starts(self):
        got = js_notes(
            """\
            export async function load(api) {
              var count = 0;
              const { data, error } = await api.get();
              const [first] = data;
              const name = first?.name
                ?? "none";
              if (error == null && count != null && count == "0") {
                try {
                  go();
                } catch (e) {
                  // ignored on purpose
                } finally {
                  stop();
                }
              }
              while (true) { break; }
              return name;
            }
            """
        )
        self.assertEqual(
            got["load()"],
            [
                (2, "tricky", "var"),
                (3, "pattern", "destructuring"),
                (3, "pattern", "await"),
                (4, "pattern", "destructuring"),
                (5, "pattern", "optional chaining ?."),
                (6, "pattern", "default with ??"),
                (7, "tricky", "== null"),
                (7, "tricky", "!= null"),
                (7, "tricky", "loose equality =="),
                (8, "pattern", "try / catch"),
                (10, "tricky", "error ignored"),
                (12, "pattern", "try / finally"),
                (16, "pattern", "endless loop"),
            ],
        )

    def test_a_catch_that_does_something_and_strict_equality_get_no_tricky_note(self):
        got = js_notes("export function f(x) {\n  try { go(); } catch (e) { log(e); }\n  return x === null;\n}\n", "t.js")
        self.assertEqual(got["f()"], [(2, "pattern", "try / catch")])

    def test_security_facts_carry_the_line_of_their_first_call(self):
        box = javascript._file("t.js", b"export function f() {\n  const k = 1;\n  return process.env.API_KEY;\n}\n")[0]
        (sec,) = box["children"][0]["meet_your_code"]["security"]
        self.assertEqual(sec["fact"]["line"], 3)

    def test_note_text_is_the_same_every_time_it_appears(self):
        box = javascript._file("t.js", b"export async function a() { await x(); }\nexport async function b() { await y(); }\n")[0]
        texts = {n["text"] for kid in box["children"] for n in kid["meet_your_code"]["notes"]}
        self.assertEqual(len(texts), 1)
        self.assertTrue(re.match(r"await pauses", texts.pop()))


# Every note's words, pinned: a changed explanation must be a deliberate change here, checked for truth.
EVERY_PATTERN_PY = textwrap.dedent(
    """\
        @cache
        def f(path, *args, cache={}, **kw):
            global LOADED
            if not path:
                return None
            with open(path) as fh:
                rows = [x for x in fh]
                s = {x for x in rows}
                d = {x: 1 for x in rows}
                g = (x for x in rows)
            try:
                go()
            except:
                pass
            try:
                go()
            except Exception as exc:
                raise RuntimeError("bad") from exc
            try:
                go()
            except BaseException:
                raise ValueError("x") from None
            finally:
                stop()
            try:
                go()
            except* KeyError:
                log()
            while True:
                if (n := len(rows)) > 2:
                    break
            return sorted(rows, key=lambda r: r)

        async def h(xs):
            await xs
            yield 1

        def k(xs):
            yield from xs
    """
)
EVERY_PATTERN_JS = textwrap.dedent(
    """\
        export async function load(api) {
          var count = 0;
          const { data } = await api.get();
          const [first] = data;
          const name = first?.name ?? "none";
          if (count == null) go();
          if (count != null) go();
          if (count == "0") go();
          try { go(); } catch (e) { } finally { stop(); }
          while (true) { break; }
          return name;
        }
    """
)
WORDS = {
    "py decorator": "The @ line wraps the definition below it: when Python reaches the definition, it hands the function or class to cache and keeps whatever comes back under the same name.",
    "py shared default value": "This default {} is made once, when the function is defined, and every call shares it: if the function changes it, the change is still there on the next call.",
    "py flexible arguments": "*args collects any extra positional arguments into a tuple; **kw collects any extra named arguments into a dictionary.",
    "py changes a shared name": "global LOADED lets this function replace LOADED outside itself: other code that reads LOADED afterwards sees the new value.",
    "py guard clause": "If this condition holds, the function leaves right here (return), so the lines after it only run when the condition does not hold.",
    "py with block": "with runs a setup step now and promises a matching exit step: when the block ends, even because of an error, Python runs the exit step (for a file, that closes it).",
    "py comprehension": (
        "[x for x in items] builds a new list by running a loop inside the brackets, in one expression.",
        "{x for x in items} builds a new set (no duplicates) by running a loop inside the braces.",
        "{k: v for ...} builds a new dictionary by running a loop inside the braces.",
        "(x for x in items) makes the values one at a time, only as something asks for the next one.",
    ),
    "py try / except": "If code inside try raises an error that one of the excepts below names, Python runs that except block instead of passing the error up to whoever called this code.",
    "py catches everything": (
        "A bare except: catches every error, even Ctrl+C and a request to exit, so an unexpected bug lands here too.",
        "except BaseException catches every error, even Ctrl+C and a request to exit, so an unexpected bug lands here too.",
    ),
    "py error ignored": "This except does nothing with the error: the program carries on as if nothing went wrong, and nobody is told.",
    "py catches almost everything": "except Exception catches almost every error, not only the one this code expects, so an unexpected bug lands here too.",
    "py raise ... from": "raise ... from keeps the original error attached as the cause, so the error report shows both.",
    "py try / finally": "The finally block below runs whether or not an error happened in the try.",
    "py raise ... from None": "raise ... from None hides the original error: the error report shows only this new one.",
    "py try / except*": "except* handles an error group: each except* takes the errors in the group that it names, and any errors no except* names still go up to whoever called this code.",
    "py endless loop": "while True has no end condition of its own: the loop runs until a break, return or error inside it stops it.",
    "py walrus :=": "name := value stores the value in name and uses it in the same expression.",
    "py lambda": "lambda makes a small function with no name, written as one expression.",
    "py await": "await pauses this function until the awaited work finishes; meanwhile other tasks can run.",
    "py generator (yield)": "yield makes the function it sits in a generator: it hands back one value, pauses here, and carries on only when the next value is asked for.",
    "py generator (yield from)": "yield from makes the function it sits in a generator and hands over to another iterable: each value that iterable produces is passed straight out, one at a time, until it runs out.",
    "js var": "var is shared by the whole enclosing function (at the top level, the whole file), not only the block it is written in, and its name can be used above this line without an error; let and const are limited to their block.",
    "js destructuring": (
        "{ a, b } = value pulls the named parts out of value into variables of their own.",
        "[a, b] = value pulls items out of value by position into variables of their own.",
    ),
    "js await": "await pauses this function until the awaited work finishes; meanwhile other code can run.",
    "js default with ??": "a ?? b uses b only when a is null or undefined; 0, false and empty text are kept.",
    "js optional chaining ?.": "?. stops and gives undefined when the value on its left is null or undefined, instead of throwing an error.",
    "js == null": "x == null is true when x is null or undefined: a common shorthand, since === null would miss undefined.",
    "js != null": "x != null is true only when x is neither null nor undefined: a common shorthand that covers both.",
    "js loose equality ==": "== converts types before comparing (so \"1\" == 1 is true); === compares without converting.",
    "js error ignored": "This catch block is empty: the error is dropped and the code carries on as if nothing went wrong.",
    "js try / catch": "If code inside try throws an error, JavaScript runs the catch block instead of passing the error up to whoever called this code.",
    "js try / finally": "The finally block runs whether or not an error was thrown in the try above it.",
    "js endless loop": "while (true) has no end condition of its own: the loop runs until a break, return or error inside it stops it.",
}


class WordsTest(unittest.TestCase):
    def test_every_note_says_exactly_its_reviewed_words(self):
        said = {}
        for kid in python_file("t.py", EVERY_PATTERN_PY.encode())["children"]:
            for n in kid["meet_your_code"]["notes"]:
                said.setdefault(f"py {n['name']}", set()).add(n["text"])
        for kid in javascript._file("t.js", EVERY_PATTERN_JS.encode())[0]["children"]:
            for n in kid["meet_your_code"]["notes"]:
                said.setdefault(f"js {n['name']}", set()).add(n["text"])
        self.assertEqual(said, {k: set(v) if isinstance(v, tuple) else {v} for k, v in WORDS.items()})


if __name__ == "__main__":
    unittest.main()
