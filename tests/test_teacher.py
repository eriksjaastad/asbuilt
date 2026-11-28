"""Tests for the interactive AI Teacher and Teach-Back verifier (`asbuilt.teacher` & `server.py`)."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from asbuilt import teach
from asbuilt.state import PlanError
from asbuilt.teacher import STYLES, check_teach_back, explain, main

REPO_ROOT = Path(__file__).resolve().parent.parent


def write_files(root: Path, files: dict[str, str]) -> None:
    """Write `{relative_path: text}` under `root`, creating parent directories."""
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


class TeacherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name, "studio-app")
        write_files(
            self.root,
            {
                "pyproject.toml": '[project]\nname = "studio-app"\ndependencies = ["requests>=2.31"]\n',
                "DECISIONS.md": (
                    "## D-001 Keep API keys in environment variables (#101)\n"
                    "Never commit STUDIO_API_KEY into source files.\n"
                ),
                "kiln.py": (
                    "import os\n"
                    "import requests\n\n"
                    "def fire_kiln():\n"
                    '    key = os.environ.get("STUDIO_API_KEY")\n'
                    "    try:\n"
                    '        return requests.post("https://kiln.example.com/fire", data=key, timeout=10)\n'
                    "    except requests.RequestException:\n"
                    "        return None\n\n"
                    'if __name__ == "__main__":\n'
                    "    fire_kiln()\n"
                ),
            },
        )
        self.packet = teach.build(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_mock_explain_returns_curriculum_lessons_across_all_styles_and_questions(self):
        for qid in teach.QUESTION_IDS:
            for style in STYLES:
                res = explain(self.packet, qid, style=style)
                self.assertEqual(res["question_id"], qid)
                self.assertEqual(res["style"], style)
                self.assertEqual(res["source"], "curriculum")
                self.assertTrue(res["lesson"])
                self.assertTrue(res["analogy"])
                self.assertTrue(res["check_question"])
                for bid in res["box_ids"]:
                    self.assertIn(bid, self.packet["box_ids"])

        # Follow-up question is incorporated in curriculum mode.
        follow = explain(
            self.packet,
            "secrets",
            style="analogy",
            follow_up="Explain it like a ceramics kiln",
        )
        self.assertIn("Explain it like a ceramics kiln", follow["lesson"])
        self.assertIn("STUDIO_API_KEY", follow["lesson"])

    def test_live_model_explain_validates_schema_and_refuses_unknown_box_ids_per_d002(self):
        valid_box = self.packet["box_ids"][0]
        seen_prompts = []

        def good_model(prompt: str) -> str:
            seen_prompts.append(prompt)
            return json.dumps(
                {
                    "lesson": "fire_kiln() reads STUDIO_API_KEY from the environment before calling the kiln service.",
                    "analogy": "Like checking the temperature gauge key from the studio wall cabinet before lighting the kiln.",
                    "check_question": "Where does fire_kiln() read STUDIO_API_KEY from?",
                    "box_ids": [valid_box],
                }
            )

        res = explain(
            self.packet,
            "secrets",
            style="analogy",
            follow_up="Use a ceramics analogy",
            connection=good_model,
        )
        self.assertEqual(res["source"], "model")
        self.assertEqual(res["box_ids"], [valid_box])
        self.assertIn("Use a ceramics analogy", seen_prompts[0])
        self.assertIn("D-001", seen_prompts[0])

        # Markdown-fenced JSON is accepted when valid.
        fenced_res = explain(
            self.packet,
            "secrets",
            connection=lambda _p: "```json\n" + good_model(_p) + "\n```",
        )
        self.assertEqual(fenced_res["source"], "model")

        # Hallucinated box_id is strictly refused (D-002).
        def hallucinating_model(_prompt: str) -> str:
            return json.dumps(
                {
                    "lesson": "Hallucinated box lesson.",
                    "analogy": "An analogy.",
                    "check_question": "A question?",
                    "box_ids": ["kiln.py:invented_function:999"],
                }
            )

        with self.assertRaisesRegex(PlanError, "unknown box_id"):
            explain(self.packet, "secrets", connection=hallucinating_model)

        # Malformed JSON or missing keys are refused.
        with self.assertRaisesRegex(PlanError, "not valid JSON"):
            explain(self.packet, "secrets", connection=lambda _p: "not json at all")
        with self.assertRaisesRegex(PlanError, "schema"):
            explain(self.packet, "secrets", connection=lambda _p: '{"lesson": "only one key"}')

    def test_deterministic_teach_back_grades_solid_partial_and_needs_review(self):
        solid = check_teach_back(
            self.packet,
            "secrets",
            "fire_kiln reads STUDIO_API_KEY from the environment so the key stays out of code.",
        )
        self.assertEqual(solid["source"], "curriculum")
        self.assertEqual(solid["verdict"], "solid")
        self.assertGreaterEqual(len(solid["what_you_nailed"]), 2)

        partial = check_teach_back(
            self.packet,
            "secrets",
            "It reads STUDIO_API_KEY somewhere.",
        )
        self.assertEqual(partial["verdict"], "partial")
        self.assertEqual(len(partial["what_you_nailed"]), 1)
        self.assertGreaterEqual(len(partial["what_to_add"]), 1)

        needs_review = check_teach_back(
            self.packet,
            "secrets",
            "I have no idea, the AI wrote it.",
        )
        self.assertEqual(needs_review["verdict"], "needs_review")
        self.assertEqual(needs_review["what_you_nailed"], [])
        self.assertGreaterEqual(len(needs_review["what_to_add"]), 1)

    def test_live_model_teach_back_validates_schema_and_refuses_unknown_box_ids(self):
        valid_box = self.packet["box_ids"][0]

        def good_coach(_prompt: str) -> str:
            return json.dumps(
                {
                    "verdict": "solid",
                    "what_you_nailed": ["Reads STUDIO_API_KEY from os.environ in fire_kiln()"],
                    "what_to_add": ["Also mention that D-001 recorded this decision"],
                    "coach_reply": "Great job! You know exactly where STUDIO_API_KEY comes from.",
                    "box_ids": [valid_box],
                }
            )

        res = check_teach_back(
            self.packet,
            "secrets",
            "fire_kiln reads STUDIO_API_KEY from os.environ",
            connection=good_coach,
        )
        self.assertEqual(res["source"], "model")
        self.assertEqual(res["verdict"], "solid")
        self.assertEqual(res["box_ids"], [valid_box])

        # Hallucinated box ID in teach-back is refused.
        def bad_box_coach(_prompt: str) -> str:
            return json.dumps(
                {
                    "verdict": "solid",
                    "what_you_nailed": ["Good"],
                    "what_to_add": ["More"],
                    "coach_reply": "Nice!",
                    "box_ids": ["fake.py:nope:1"],
                }
            )

        with self.assertRaisesRegex(PlanError, "unknown box_id"):
            check_teach_back(self.packet, "secrets", "My answer", connection=bad_box_coach)

        # Invalid verdict is refused.
        def bad_verdict_coach(_prompt: str) -> str:
            return json.dumps(
                {
                    "verdict": "perfect",
                    "what_you_nailed": ["Good"],
                    "what_to_add": ["More"],
                    "coach_reply": "Nice!",
                    "box_ids": [],
                }
            )

        with self.assertRaisesRegex(PlanError, "verdict"):
            check_teach_back(self.packet, "secrets", "My answer", connection=bad_verdict_coach)

    def test_invalid_inputs_raise_plan_error(self):
        with self.assertRaisesRegex(PlanError, "unknown style"):
            explain(self.packet, "secrets", style="dance")
        with self.assertRaisesRegex(PlanError, "unknown question"):
            explain(self.packet, "quantum_physics")
        with self.assertRaisesRegex(PlanError, "cannot be empty"):
            check_teach_back(self.packet, "secrets", "   ")

    def test_cli_runs_explain_and_teach_back_and_returns_2_on_error(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(self.root), "--question", "network_failures", "--style", "pseudocode"])
        self.assertEqual(code, 0)
        explained = json.loads(out.getvalue())
        self.assertEqual(explained["question_id"], "network_failures")
        self.assertEqual(explained["style"], "pseudocode")

        out_tb, err_tb = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_tb), contextlib.redirect_stderr(err_tb):
            code_tb = main(
                [
                    str(self.root),
                    "--question",
                    "secrets",
                    "--teach-back",
                    "fire_kiln reads STUDIO_API_KEY from the environment",
                ]
            )
        self.assertEqual(code_tb, 0)
        checked = json.loads(out_tb.getvalue())
        self.assertEqual(checked["verdict"], "solid")

        out_bad, err_bad = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out_bad), contextlib.redirect_stderr(err_bad):
            code_bad = main([str(Path(self.tmp.name, "missing"))])
        self.assertEqual(code_bad, 2)
        self.assertIn("asbuilt.teacher:", err_bad.getvalue())


if __name__ == "__main__":
    unittest.main()
