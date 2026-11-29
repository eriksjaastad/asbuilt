import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code.connections import ClaudeCLI, ConnectionFailed
from meet_your_code.notes import annotate, main
from meet_your_code.state import PlanError

SENTENCE = "This function calls one other function and returns whatever that returns."


def chart():
    child = lambda i, text, **extra: {"id": i, "labels": [{"text": f"{i}()"}], "meet_your_code": {"text": text, **extra}}
    return {"id": "meet-your-code:built", "children": [{"id": "t.py", "labels": [{"text": "t.py"}], "children": [
        child("f", "def f():\n    return g()\n", proven=SENTENCE), child("h", "def h():\n    return 1\n"),
    ]}]}


def ids(plan):
    found, todo = [], [plan]
    while todo:
        box = todo.pop()
        todo.extend(box.get("children") or [])
        found.append(box["id"])
    return sorted(found)


class NotesTest(unittest.TestCase):
    def test_a_valid_note_lands_on_that_box_and_the_mock_adds_none(self):
        plan = chart()
        reply = '```json\n{"notes": [{"id": "f", "label": "tricky part", "text": " the name hides the call "}]}\n```'
        out = annotate(plan, "plan.json", lambda prompt: reply)
        self.assertEqual(ids(out), ids(plan))
        noted, other = [c["meet_your_code"] for c in out["children"][0]["children"]]
        self.assertEqual(noted["model"], [{"label": "tricky part", "text": "the name hides the call"}])
        self.assertEqual(noted["proven"], SENTENCE)
        self.assertNotIn("model", other)
        with mock.patch.dict(os.environ, {"MEET_YOUR_CODE_MODEL": ""}):
            self.assertNotIn("model", annotate(plan, "plan.json")["children"][0]["children"][0]["meet_your_code"])
        before = json.dumps(plan)
        bad = (
            "not json",
            '{"notes": [{"id": "no-such", "label": "tricky part", "text": "x"}]}',
            '{"notes": [{"id": "f", "label": "guess", "text": "x"}]}',
            '{"notes": [{"id": "f", "label": "common pattern", "text": "two\\nlines"}]}',
        )
        for reply in bad:
            with self.assertRaises(PlanError):
                annotate(plan, "plan.json", lambda prompt, reply=reply: reply)
        self.assertEqual(json.dumps(plan), before)

    def test_a_bad_reply_or_a_failed_call_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp, "plan.json"), Path(tmp, "out.json")
            src.write_text(json.dumps(chart()))
            quiet = mock.patch.dict(os.environ, {"MEET_YOUR_CODE_MODEL": ""})
            with quiet:
                self.assertEqual(main([str(src), str(out)]), 0)
            kept = out.read_text()
            written = json.loads(kept)
            self.assertNotIn("model", written["children"][0]["children"][0]["meet_your_code"])
            self.assertEqual(ids(written), ids(chart()))
            with quiet, mock.patch("meet_your_code.notes.ask", return_value="not json"), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(src), str(out)]), 2)
            self.assertEqual(err.getvalue().count("\n"), 1)
            self.assertTrue(err.getvalue().startswith("meet_your_code.notes: "))
            failed = ConnectionFailed("OpenRouter could not be reached.")
            with quiet, mock.patch("meet_your_code.notes.ask", side_effect=failed), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(main([str(src), str(out)]), 2)
            self.assertIn("could not be reached", err.getvalue())
            self.assertEqual(out.read_text(), kept)

    def test_a_run_that_returns_no_notes_leaves_model_notes_already_there(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp, "plan.json")
            plan = chart()
            paid = [{"label": "tricky part", "text": "paid for"}]
            plan["children"][0]["children"][0]["meet_your_code"]["model"] = paid
            src.write_text(json.dumps(plan))
            with mock.patch.dict(os.environ, {"MEET_YOUR_CODE_MODEL": ""}):
                self.assertEqual(main([str(src), str(src)]), 0)
            kept = json.loads(src.read_text())["children"][0]["children"][0]["meet_your_code"]["model"]
            self.assertEqual(kept, paid)

    def test_a_missing_claude_program_prints_one_line_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp, "built.json"), Path(tmp, "noted.json")
            src.write_text(json.dumps(chart()))

            def missing(command=("claude",), timeout=300):
                return ClaudeCLI(("/no/such/claude",), timeout)

            with mock.patch.dict(os.environ, {"MEET_YOUR_CODE_MODEL": "claude"}, clear=False):
                os.environ.pop("OPENROUTER_API_KEY", None)
                with mock.patch("meet_your_code.connections.ClaudeCLI", missing):
                    with contextlib.redirect_stderr(io.StringIO()) as err:
                        self.assertEqual(main([str(src), str(out)]), 2)
            self.assertEqual(err.getvalue().count("\n"), 1)
            self.assertIn("install Claude Code", err.getvalue())
            self.assertFalse(out.exists())
