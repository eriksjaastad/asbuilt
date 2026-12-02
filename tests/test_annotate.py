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


class JavaScriptNotesTest(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
