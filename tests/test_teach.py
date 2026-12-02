"""Tests for the deterministic teaching curriculum and 'Questions You'll Be Asked' packet (`meet_your_code.teach`)."""

import contextlib
import io
import itertools
import json
import tempfile
import unittest
from pathlib import Path

from meet_your_code import javascript, overview, teach
from meet_your_code.state import PlanError
from meet_your_code.teach import QUESTION_IDS, build, main
from meet_your_code.teacher import ANGLES, check_teach_back, explain

REPO_ROOT = Path(__file__).resolve().parent.parent


def write_files(root: Path, files: dict[str, str]) -> None:
    """Write `{relative_path: text}` under `root`, creating parent directories."""
    for rel, text in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")


class TeachTest(unittest.TestCase):
    def test_own_repo_teaches_its_own_secrets_network_writes_libraries_and_architecture(self):
        packet = build(REPO_ROOT)
        self.assertEqual(json.loads(json.dumps(packet, ensure_ascii=False)), packet)
        self.assertEqual(packet["project"], "meet-your-code")
        self.assertEqual(set(packet["modes"]), {"vibe", "pro"})
        self.assertEqual(tuple(q["id"] for q in packet["questions"]), QUESTION_IDS)

        by_id = {q["id"]: q for q in packet["questions"]}
        all_boxes = set(packet["box_ids"])
        self.assertGreater(len(all_boxes), 50)

        # Every box ID referenced by any question card must exist in the charted boxes (D-002).
        for q in packet["questions"]:
            for bid in q["box_ids"]:
                self.assertIn(bid, all_boxes, f"{q['id']} referenced unknown box {bid}")

        # Q1: Secrets & environment settings (connections.py reads MEET_YOUR_CODE_MODEL, the old ASBUILT_MODEL & OPENROUTER_API_KEY).
        secrets = by_id["secrets"]
        self.assertIn("OPENROUTER_API_KEY", secrets["named_keys"])
        self.assertIn("MEET_YOUR_CODE_MODEL", secrets["named_keys"])
        self.assertIn("ASBUILT_MODEL", secrets["named_keys"])
        self.assertGreaterEqual(secrets["counts"]["total"], 2)
        self.assertIn("OPENROUTER_API_KEY", secrets["vibe_summary"])
        self.assertIn("OPENROUTER_API_KEY", secrets["pro_summary"])

        # Q2: Network calls & commands (connections.py calls openrouter / subprocess claude).
        net = by_id["network_failures"]
        self.assertGreaterEqual(net["counts"]["total"], 2)
        self.assertGreaterEqual(net["counts"]["caught"], 1)
        ways = {item["way"] for item in net["items"]}
        self.assertTrue({"send", "command"} <= ways, ways)

        # Q3: Data entry points, writes, and models.
        data_q = by_id["data_and_writes"]
        self.assertGreater(data_q["counts"]["entry_components"], 0)
        self.assertGreater(data_q["counts"]["write_boxes"], 0)

        # Q4: Libraries (pyproject.toml + package.json).
        libs = by_id["libraries"]
        pkg_names = {item["name"] for item in libs["items"]}
        self.assertTrue({"tree-sitter", "elkjs", "roughjs"} <= pkg_names)
        self.assertGreater(libs["counts"]["runtime"], 0)

        # Q5: Architecture (Python + JS components & shared helpers).
        arch = by_id["architecture"]
        self.assertGreater(arch["counts"]["components"], 5)
        self.assertGreater(arch["counts"]["shared_files"], 0)
        langs = {c["language"] for c in arch["components"]}
        self.assertEqual(langs, {"python", "javascript"})

    def test_every_count_the_page_reads_is_one_teach_emits(self):
        # The page's scorecards and pills read `counts` keys; a key teach never emits shows a confident 0.
        import re

        page = (REPO_ROOT / "src/meet_your_code/page/overview.js").read_text(encoding="utf-8")

        def body(start: str, end: str) -> str:
            return page[page.index(start) : page.index(end)]

        readers = body("function questionPill", "function questionIcon") + body(
            "export function renderQuestionVisual", "function renderTeacher"
        )
        read = set(re.findall(r"\bc\??\.([a-z_]+)", readers))
        emitted = {key for q in build(REPO_ROOT)["questions"] for key in (q.get("counts") or {})}
        self.assertTrue(read, "the page reads no counts; the pattern is stale")
        self.assertEqual(read - emitted, set())

        visual_readers = body("export function renderQuestionVisual", "function renderTeacher")
        path_read = set(re.findall(r"\bp\.([a-z_]+)", visual_readers))
        path_emitted = {key for q in build(REPO_ROOT)["questions"] for key in (q.get("path") or {})}
        self.assertEqual(path_emitted, path_read)

    def test_question_paths_distinguish_proven_entry_reachability_from_unreached_boxes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "paths-demo")
            write_files(
                root,
                {
                    "pyproject.toml": '[project]\nname = "p"\ndependencies = ["requests>=2"]\n[dependency-groups]\ndev = ["ruff"]\n',
                    "shared.py": 'import os\ndef read_cfg():\n    return os.environ.get("CFG_KEY")\n',
                    "one.py": (
                        "from pathlib import Path\nimport requests\nfrom shared import read_cfg\n"
                        "def run_one():\n    Path('a.txt').write_text(read_cfg() or '')\n"
                        "    return requests.get('https://one.example/ok', timeout=3)\n"
                        "if __name__ == '__main__':\n    run_one()\n"
                    ),
                    "two.py": (
                        "import openai\nfrom shared import read_cfg\n"
                        "def unreached_ai():\n    return openai.OpenAI()\n"
                        "def run_two():\n    return read_cfg()\n"
                        "if __name__ == '__main__':\n    run_two()\n"
                    ),
                },
            )
            by_id = {q["id"]: q for q in build(root)["questions"]}
            self.assertEqual(
                by_id["secrets"]["path"],
                {"entries": ["one", "two"], "keys": ["CFG_KEY"], "boxes": ["read_cfg()"], "lead_key": "CFG_KEY", "lead_how": "read"},
            )
            self.assertEqual(by_id["network_failures"]["path"], {"entries": ["one"], "boxes": ["run_one()"], "targets": ["one.example"]})
            self.assertEqual(by_id["data_and_writes"]["path"]["write_entry"], "one")
            self.assertEqual(by_id["data_and_writes"]["path"]["model_entry"], "")
            self.assertEqual(by_id["data_and_writes"]["path"]["input_entry"], "")
            self.assertEqual(by_id["libraries"]["path"], {"manifests": ["pyproject.toml"], "runtime_names": ["requests"], "dev_names": ["ruff"]})
            self.assertEqual(by_id["architecture"]["path"]["shared_names"], ["shared.py"])
            self.assertEqual(by_id["architecture"]["path"]["unreached_names"], ["unreached_ai()"])

            # Mixed reachability (3 unreachable writers before 1 reachable writer, multiple entries, dynamic env, mixed manifests).
            mixed = Path(tmp, "mixed-endpoints")
            write_files(
                mixed,
                {
                    "pyproject.toml": '[project]\nname = "empty-py"\n',
                    "package.json": '{"name":"w","dependencies":{"express":"^4"},"devDependencies":{"eslint":"^9"}}\n',
                    "alpha.py": 'import os\ndef read_dyn(k):\n    return os.environ[k]\ndef unreached_lit():\n    return os.environ["OTHER_KEY"]\nif __name__ == "__main__":\n    read_dyn("X")\n',
                    "beta.py": (
                        "from pathlib import Path\n"
                        "def u1(): Path('1').write_text('x')\n"
                        "def u2(): Path('2').write_text('x')\n"
                        "def u3(): Path('3').write_text('x')\n"
                        "def save_beta(): Path('b').write_text('x')\n"
                        "if __name__ == '__main__':\n    save_beta()\n"
                    ),
                },
            )
            m_by_id = {q["id"]: q for q in build(mixed)["questions"]}
            self.assertEqual(m_by_id["secrets"]["path"]["lead_key"], "dynamic key")
            self.assertEqual(m_by_id["secrets"]["path"]["boxes"][0], "read_dyn()")
            self.assertEqual(m_by_id["data_and_writes"]["path"]["write_entry"], "beta")
            self.assertEqual(m_by_id["data_and_writes"]["path"]["writes"][0], "save_beta()")
            self.assertEqual(
                m_by_id["libraries"]["path"],
                {"manifests": ["package.json"], "runtime_names": ["express (package.json)"], "dev_names": ["eslint (package.json)"]},
            )

            # Environment mutations preserve `lead_how` (`set`, `default`, `write`, `remove`, `check`).
            for how_label, stmt, expected_how in (
                ("set", 'os.environ["F"] = "1"', "set"),
                ("default", 'os.environ.setdefault("F", "1")', "default"),
                ("write", 'os.environ.update({"F": "1"})', "write"),
                ("remove", 'del os.environ["F"]', "remove"),
                ("check", 'return "F" in os.environ', "check"),
            ):
                edir = Path(tmp, f"env-{how_label}")
                write_files(edir, {"e.py": f"import os\ndef f():\n    {stmt}\n"})
                self.assertEqual(build(edir)["questions"][0]["path"]["lead_how"], expected_how)

    def test_network_failures_distinguishes_caught_with_timeout_from_uncaught_without_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "net-demo")
            write_files(
                root,
                {
                    "client.py": (
                        "import requests\n\n"
                        "def safe_fetch():\n"
                        "    try:\n"
                        '        return requests.get("https://api.example.com/status", timeout=5)\n'
                        "    except requests.RequestException:\n"
                        "        return None\n\n"
                        "def risky_fetch():\n"
                        '    return requests.post("https://api.example.com/save", data="x")\n'
                    ),
                },
            )
            packet = build(root)
            net = next(q for q in packet["questions"] if q["id"] == "network_failures")
            self.assertEqual(net["counts"]["total"], 2)
            self.assertEqual(net["counts"]["caught"], 1)
            self.assertEqual(net["counts"]["uncaught"], 1)
            self.assertEqual(net["counts"]["no_timeout"], 1)

            by_box = {item["box_name"]: item for item in net["items"]}
            safe = by_box["safe_fetch()"]
            self.assertTrue(safe["caught"])
            self.assertEqual(safe["timeout"], "passed")
            self.assertEqual(safe["host"], "api.example.com")
            self.assertIn("try block", safe["vibe"])
            self.assertIn("timeout", safe["vibe"])

            risky = by_box["risky_fetch()"]
            self.assertFalse(risky["caught"])
            self.assertEqual(risky["timeout"], "absent")
            self.assertTrue(risky["sends"])
            self.assertIn("Not wrapped in a try block", risky["vibe"])
            self.assertIn("No timeout is set", risky["vibe"])

    def test_secrets_input_writes_and_models_are_captured_with_exact_spans(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "app")
            write_files(
                root,
                {
                    "pyproject.toml": '[project]\nname = "voice-app"\ndependencies = ["openai>=1.0"]\n',
                    "app.py": (
                        "import os\n"
                        "from pathlib import Path\n"
                        "import openai\n\n"
                        "def ask_user():\n"
                        '    key = os.environ["OPENAI_API_KEY"]\n'
                        '    prompt = input("Ask: ")\n'
                        "    client = openai.OpenAI(api_key=key)\n"
                        '    Path("out.txt").write_text(prompt)\n'
                        "    return client\n\n"
                        "def unused_helper():\n"
                        "    return 1\n\n"
                        'if __name__ == "__main__":\n'
                        "    ask_user()\n"
                    ),
                },
            )
            packet = build(root)
            by_id = {q["id"]: q for q in packet["questions"]}

            secrets = by_id["secrets"]
            self.assertEqual(secrets["named_keys"], ["OPENAI_API_KEY"])
            self.assertEqual(secrets["items"][0]["span"], "lines 5-10 of app.py")

            data_q = by_id["data_and_writes"]
            self.assertEqual(data_q["counts"]["entry_components"], 1)
            self.assertEqual(data_q["counts"]["input_boxes"], 1)
            self.assertEqual(data_q["counts"]["write_boxes"], 1)
            self.assertEqual(data_q["counts"]["model_boxes"], 1)

            arch = by_id["architecture"]
            self.assertEqual([u["box_name"] for u in arch["no_path_found"]], ["unused_helper()"])
            self.assertIn("does not prove they are dead code", arch["vibe_summary"])

    def test_javascript_project_populates_secrets_and_network_questions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "web")
            write_files(
                root,
                {
                    "package.json": json.dumps(
                        {
                            "name": "web-client",
                            "dependencies": {"axios": "^1.7.0"},
                            "devDependencies": {"vitest": "^2.0.0"},
                        }
                    ),
                    "index.ts": (
                        "export async function loadProfile() {\n"
                        "  const token = process.env.API_TOKEN;\n"
                        '  return fetch("https://api.example.org/me", { headers: { Authorization: token } });\n'
                        "}\n"
                    ),
                },
            )
            packet = build(root)
            by_id = {q["id"]: q for q in packet["questions"]}
            self.assertEqual(by_id["secrets"]["named_keys"], ["API_TOKEN"])
            self.assertEqual(by_id["network_failures"]["counts"]["total"], 1)
            self.assertEqual(by_id["network_failures"]["items"][0]["host"], "api.example.org")
            self.assertEqual(by_id["libraries"]["counts"]["runtime"], 1)
            self.assertEqual(by_id["libraries"]["counts"]["dev"], 1)

    def test_an_absence_is_only_claimed_for_what_was_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "app")
            write_files(root, {"main.py": "def main():\n    return 1\n"})
            (root / "broken.py").write_bytes(b"\xff\xfe not python \x00")
            packet = build(root)
        questions = {q["id"]: q for q in packet["questions"]}
        self.assertTrue(packet["problems"])
        for qid in ("secrets", "network_failures", "architecture"):
            summary = questions[qid]["vibe_summary"]
            self.assertIn("could not be read", summary, qid)
            self.assertIn("Meet Your Code lists what it skipped", summary, qid)
            self.assertNotIn("problems list", summary, qid)  # the page has no list by that name
            self.assertNotIn("runs locally", summary, qid)
            self.assertNotIn("Every charted function", summary, qid)

    def test_reachability_is_not_claimed_when_nothing_was_proven_to_run(self):
        from meet_your_code.teach import from_overview

        payload = {"project": "demo", "packages": [], "components": None, "files": ["a.py"],
                   "boxes": {}, "skipped": []}
        architecture = from_overview(payload)["questions"][-1]
        self.assertNotIn("reachable", architecture["vibe_summary"])

    def test_counts_read_as_plain_english_and_the_libraries_question_promises_no_why(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "app")
            write_files(root, {
                "pyproject.toml": '[project]\nname = "app"\ndependencies = ["requests"]\n',
                "main.py": (
                    "def save(text):\n    with open('out.txt', 'w') as f:\n        f.write(text)\n\n"
                    "if __name__ == '__main__':\n    save(input())\n"
                ),
            })
            questions = {q["id"]: q for q in build(root)["questions"]}
        writes = questions["data_and_writes"]["vibe_summary"]
        self.assertIn("1 function writes or changes files on disk.", writes)
        self.assertNotIn("1 functions", writes)
        libraries = questions["libraries"]
        self.assertEqual(libraries["question"], "Which libraries does this project use, and what are they for?")
        # Nothing is installed in this temp project, so no description can be promised.
        self.assertIn("None is installed here", libraries["vibe_summary"])
        self.assertNotIn("each one with its makers", libraries["vibe_summary"])

    def test_the_libraries_answer_promises_descriptions_only_for_installed_packages(self):
        from meet_your_code.teach import from_overview

        def answer(summaries):
            pkgs = [{"name": f"p{i}", "registry": "pypi", "dev": False, "summary": s} for i, s in enumerate(summaries)]
            payload = {"project": "x", "packages": pkgs, "packages_read": ["pyproject.toml"], "files": [], "boxes": {}}
            return next(q for q in from_overview(payload)["questions"] if q["id"] == "libraries")["vibe_summary"]

        self.assertIn("each one with its makers' own one-line description", answer(["A", "B"]))
        some = answer(["A", ""])
        self.assertIn("for the 1 that are installed here", some)
        self.assertNotIn("each one with", some)
        self.assertIn("None is installed here", answer(["", ""]))

    def test_cli_prints_json_and_returns_exit_2_on_missing_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "simple")
            write_files(root, {"run.py": "def hi():\n    return 1\n"})
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = main([str(root)])
            self.assertEqual(code, 0)
            parsed = json.loads(out.getvalue())
            self.assertEqual(parsed["project"], "simple")
            self.assertEqual(tuple(q["id"] for q in parsed["questions"]), QUESTION_IDS)

            out_err, err_err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_err), contextlib.redirect_stderr(err_err):
                bad_code = main([str(Path(tmp, "does-not-exist"))])
            self.assertEqual(bad_code, 2)
            self.assertEqual(out_err.getvalue(), "")
            self.assertIn("meet_your_code.teach:", err_err.getvalue())

    def test_empty_folder_raises_plan_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PlanError):
                build(Path(tmp))


class TeachGrammarTest(unittest.TestCase):
    def test_one_call_reads_in_the_singular(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_files(Path(tmp), {"app.py": "import requests\n\n\ndef fetch():\n    return requests.get('https://example.com')\n"})
            q = next(q for q in build(Path(tmp))["questions"] if q["id"] == "network_failures")
        self.assertIn("1 of them is not inside a try block", q["vibe_summary"])
        self.assertIn("1 call omits a timeout or passes timeout=None", q["vibe_summary"])


SHOP = {
    "pyproject.toml": '[project]\nname = "shop"\n\n[project.scripts]\nshop = "shop.cli:main"\n',
    "shop/__init__.py": "",
    "shop/cli.py": (
        "import os\n"
        "from shop.store import save\n\n"
        "def main():\n"
        "    return load()\n\n"
        "def load():\n"
        '    return save(os.environ.get("SHOP_DIR"))\n'
    ),
    "shop/store.py": (
        "class Ledger:\n"
        "    def write(self, path):\n"
        '        with open(path, "w") as f:\n'
        '            f.write("x")\n\n'
        "def save(path):\n"
        '    with open(path, "w") as f:\n'
        '        f.write("x")\n'
        "    return Ledger()\n"
    ),
    "worker.py": (
        "from shop.store import save\n\n"
        "def run():\n"
        '    return save("out.txt")\n\n'
        'if __name__ == "__main__":\n'
        "    run()\n"
    ),
}


class ComponentLessonTest(unittest.TestCase):
    """#9295: a lesson for each component and shared helper file, from parsed facts alone (D-002)."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "shop")
            write_files(root, SHOP)
            cls.packet = build(root)
        cls.by_id = {lesson["id"]: lesson for lesson in cls.packet["lessons"]}

    def test_every_component_and_shared_file_gets_a_lesson(self):
        self.assertEqual(
            set(self.by_id), {"component:python:shop", "component:python:worker", "shared:python:shop/store.py"}
        )
        boxes = set(self.packet["box_ids"])
        for lesson in self.packet["lessons"]:
            self.assertLessEqual(set(lesson["box_ids"]), boxes, lesson["id"])

    def test_the_walk_follows_parsed_calls_to_the_deepest_marked_box(self):
        shop = self.by_id["component:python:shop"]
        self.assertEqual([s["box_name"] for s in shop["walk"]], ["main()", "load()", "save()"])
        texts = [s["text"] for s in shop["walk"]]
        self.assertEqual(texts[0], "It starts at main(), an entry function of shop, at lines 4-5 of shop/cli.py.")
        self.assertIn("main() calls load(), at lines 7-8 of shop/cli.py. load() reads SHOP_DIR from the environment.", texts)
        # Not on to Ledger: save() builds it, but its write mark comes from a method; save() writes itself.
        self.assertEqual(texts[-1], "load() calls save(), at lines 6-9 of shop/store.py. save() writes or changes files.")
        self.assertIn("shop is a command", shop["vibe_summary"])
        self.assertIn("console script shop = shop.cli:main", shop["vibe_summary"])
        self.assertIn("uses shared helpers in store.py", shop["vibe_summary"])
        self.assertIn("1 function or class uses environment settings (SHOP_DIR)", shop["vibe_summary"])

    def test_a_shared_file_is_walked_into_from_a_component_that_uses_it(self):
        store = self.by_id["shared:python:shop/store.py"]
        self.assertEqual(store["used_by"], ["shop", "worker"])
        self.assertIn("code that shop and worker both reach", store["vibe_summary"])
        self.assertEqual(store["walk"][-1]["file"], "shop/store.py")
        self.assertIn("an entry function of shop", store["walk"][0]["text"])

    def test_on_a_real_project_each_step_calls_the_next_and_a_walk_starts_at_an_entry(self):
        payload = overview.build(REPO_ROOT)
        packet = teach.from_overview(payload)
        roots = {
            f"component:{lang}:{c['name']}": set(c["roots"])
            for lang, key in (("python", "components"), ("javascript", "js_components"))
            for c in (payload.get(key) or {}).get("components", [])
        }
        walked = 0
        for lesson in packet["lessons"]:
            ids = [s["box_id"] for s in lesson["walk"]]
            for a, b in itertools.pairwise(ids):
                self.assertIn(b, payload["boxes"][a]["calls"], (lesson["id"], a, b))
                self.assertTrue(payload["boxes"][a]["name"].endswith(")"), (lesson["id"], a))  # a class ends a walk
            if ids and lesson["kind"] == "component":
                self.assertIn(ids[0], roots[lesson["id"]], lesson["id"])
            if ids and lesson["kind"] == "shared":
                self.assertEqual(lesson["walk"][-1]["file"], lesson["name"], lesson["id"])
            walked += len(ids) > 1
        self.assertGreater(walked, 3, "the own repo must exercise multi-step walks")

    def test_a_way_in_is_named_only_when_it_is_the_only_one(self):
        """With several ways in, which one leads to the walk is not parsed: no lesson may pair them."""
        shop = dict(self.by_id["component:python:shop"])
        self.assertIn("Here the way in is console script shop", teach.lesson_text(shop, "analogy"))
        shop["ways_in"] = ["console script shop = shop.cli:main", "console script shop2 = shop.cli:load"]
        for style in ANGLES:
            self.assertNotIn("console script", teach.lesson_text(shop, style), style)

    def test_a_walk_never_steps_into_code_that_may_not_run(self):
        """An inner def main() never calls, and a method of a class main() only builds, are not steps."""
        files = {
            "run.py": (
                "def main():\n"
                "    def later():\n"
                "        return save()\n"
                "    Store()\n"
                "    return 1\n\n"
                "def save():\n"
                '    with open("x", "w") as f:\n'
                '        f.write("x")\n\n'
                "class Store:\n"
                "    def keep(self):\n"
                "        return save()\n\n"
                'if __name__ == "__main__":\n'
                "    main()\n"
            )
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_files(Path(tmp), files)
            lone = build(Path(tmp))["lessons"][0]
            write_files(Path(tmp), {"run.py": files["run.py"].replace("    def later():\n        return save()\n    Store()\n", "    save()\n")})
            called = build(Path(tmp))["lessons"][0]
        # Building Store is a real call, but none of its methods is proven to run: no write is claimed.
        self.assertEqual([s["box_name"] for s in lone["walk"]], ["main()", "Store"])
        self.assertEqual(lone["walk"][-1]["does"], [])
        self.assertEqual([s["box_name"] for s in called["walk"]], ["main()", "save()"])  # the control: a real call

    def test_a_same_named_call_or_an_import_alias_never_misleads_the_walk(self):
        """An inner def's save() beside memory.save() is not a step; an alias with no inner def still is."""
        helper = 'def save():\n    with open("x", "w") as f:\n        f.write("x")\n'
        shadow = (
            "import memory\nfrom helper import save\n\n"
            "def main():\n    def later():\n        return save()\n    return memory.save()\n\n"
            'if __name__ == "__main__":\n    main()\n'
        )
        alias = 'from helper import save as persist\n\ndef main():\n    return persist()\n\nif __name__ == "__main__":\n    main()\n'
        walks = []
        for run in (shadow, alias):
            with tempfile.TemporaryDirectory() as tmp:
                write_files(Path(tmp), {"helper.py": helper, "memory.py": "def save():\n    return 1\n", "run.py": run})
                lesson = next(x for x in build(Path(tmp))["lessons"] if x["id"] == "component:python:run")
                walks.append([s["box_name"] for s in lesson["walk"]])
        self.assertNotIn(["main()", "save()"], walks[:1])
        self.assertEqual(walks[1], ["main()", "save()"])

    def test_a_shared_helper_deeper_than_the_walk_limit_is_still_walked_into(self):
        chain = "".join(f"def f{i}():\n    return f{i + 1}()\n\n" for i in range(7))
        files = {
            "app/__init__.py": "",
            "app/chain.py": f"from app.util import helper\n\n{chain}def f7():\n    return helper()\n",
            "app/util.py": "def helper():\n    return 1\n",
            "one.py": 'from app.chain import f0\n\nif __name__ == "__main__":\n    f0()\n',
            "two.py": 'from app.util import helper\n\nif __name__ == "__main__":\n    helper()\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_files(Path(tmp), files)
            lessons = {lesson["id"]: lesson for lesson in build(Path(tmp))["lessons"]}
        shared = next(lesson for lid, lesson in lessons.items() if lid.startswith("shared:"))
        self.assertTrue(shared["walk"], "a helper the finder reaches gets a walk, however deep")
        self.assertEqual(shared["walk"][-1]["box_name"], "helper()")

    def test_an_environment_operation_keeps_its_direction_without_a_key_name(self):
        for how, words in (("set", "sets an environment value"), ("remove", "removes a value from the environment"),
                           ("check", "checks whether an environment key is set"), ("read", "reads from the environment")):
            box = {"name": "f()", "badges": ["env"], "security": [{"fact": {"kind": "env", "how": how}}]}
            self.assertEqual(teach._box_does(box, "python"), [words], how)
        named = {"name": "f()", "badges": ["env"], "security": [{"fact": {"kind": "env", "how": "set", "name": "DEMO"}}]}
        self.assertEqual(teach._box_does(named, "python"), ["sets DEMO in the environment"])

    def test_a_mark_with_no_proven_call_says_can_not_does(self):
        """requests.Session() marks calls out, but building a session sends nothing."""
        box = {"name": "f()", "badges": ["calls out"], "security": []}
        self.assertEqual(teach._box_does(box, "python"), ["uses code that can talk to the network or run outside programs"])

    def test_javascript_components_and_shared_files_get_lessons_too(self):
        payload = overview.build(REPO_ROOT)
        packet = teach.from_overview(payload)
        js = payload["js_components"]
        want = {f"component:javascript:{c['name']}" for c in js["components"]}
        want |= {f"shared:javascript:{s.get('file') or s['name']}" for s in js["shared"]}
        self.assertTrue(want)
        got = {lesson["id"] for lesson in packet["lessons"] if ":javascript:" in lesson["id"]}
        self.assertEqual(got, want)
        walked = next(x["id"] for x in packet["lessons"] if x["id"] in want and len(x["walk"]) > 1)
        self.assertEqual(explain(packet, walked, style="story")["source"], "curriculum")
        self.assertEqual(check_teach_back(packet, walked, "it starts in the page")["verdict"], "not_checked")

    def test_a_part_with_no_call_path_says_so_instead_of_walking(self):
        lesson = dict(self.by_id["component:python:worker"], walk=[])
        for style in ANGLES:
            self.assertIn("no step-by-step walk into", teach.lesson_text(lesson, style))


class ComponentLessonTeacherTest(unittest.TestCase):
    """#9295: a component's lesson takes the same button and practice box as a question, offline by default."""

    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "shop")
            write_files(root, SHOP)
            cls.packet = build(root)

    def test_five_presses_give_five_different_offline_angles_for_every_lesson(self):
        import re

        raw = re.compile(r"[\w./-]+\.(?:py|js|ts|tsx|mjs):\d")
        for lesson in self.packet["lessons"]:
            said = [explain(self.packet, lesson["id"], style=style) for style in ANGLES]
            self.assertEqual(len({r["lesson"] for r in said}), 5, lesson["id"])
            for res in said:
                self.assertEqual((res["question_id"], res["source"]), (lesson["id"], "curriculum"))
                self.assertNotIn(lesson["vibe_summary"], res["lesson"])  # the answer is already on the page
                self.assertNotRegex(res["lesson"], raw)
                self.assertNotRegex(res["lesson"].lower(), r"\bchart\b")
            self.assertEqual(said[0]["check_question"], lesson["check_question"])
            self.assertIn(lesson["pro_summary"], explain(self.packet, lesson["id"], style="pro")["lesson"])

    def test_offline_practice_names_the_walk_and_never_judges_it(self):
        back = check_teach_back(self.packet, "component:python:shop", "main calls load, which never reads SHOP_DIR")
        self.assertEqual((back["verdict"], back["right"], back["wrong"]), ("not_checked", [], []))
        named = {x["text"]: x["where"] for x in back["named"]}
        # Each named fact points at the lines it was parsed from (#9297's result shape).
        self.assertEqual(named["main() calls load()"], "lines 7-8 of shop/cli.py")
        self.assertEqual(named["its code touches the environment setting SHOP_DIR"], "lines 7-8 of shop/cli.py")
        self.assertIn("load() calls save()", [x["text"] for x in back["missed"]])
        self.assertEqual(back["what_the_code_does"], self.packet["lessons"][0]["vibe_summary"])

    def test_a_live_model_may_cite_only_the_lesson_boxes(self):
        worker = next(l for l in self.packet["lessons"] if l["id"] == "component:python:worker")
        self.assertNotIn("shop/cli.py:main:4", worker["box_ids"])

        def citing(box_id):
            return lambda _p: json.dumps({"lesson": "l", "analogy": "a", "check_question": "q?", "box_ids": [box_id]})

        self.assertEqual(explain(self.packet, worker["id"], connection=citing("worker.py:run:3"))["box_ids"], ["worker.py:run:3"])
        with self.assertRaisesRegex(PlanError, "unknown box_id"):
            explain(self.packet, worker["id"], connection=citing("shop/cli.py:main:4"))
        with self.assertRaisesRegex(PlanError, "unknown question"):
            explain(self.packet, "component:python:nope")


class PairLessonTest(unittest.TestCase):
    """#9296: how two components work together, from parsed facts alone (D-002)."""

    @classmethod
    def setUpClass(cls):
        files = {
            **SHOP,
            "alone.py": 'def tick():\n    return 1\n\nif __name__ == "__main__":\n    tick()\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp, "shop")
            write_files(root, files)
            cls.packet = build(root)
        cls.pair = teach.pair_lesson(cls.packet, teach.pair_id("python", "shop", "python", "worker"))

    def test_two_components_meet_where_both_reach_and_each_handover_is_tied_to_its_box(self):
        pair = self.pair
        self.assertEqual(pair["meet"], "shop/store.py")
        self.assertEqual([[s["box_name"] for s in side["walk"]] for side in pair["sides"]], [["main()", "load()", "save()"], ["run()", "save()"]])
        vibe = pair["vibe_summary"]
        self.assertIn("they meet in the shared helper file shop/store.py", vibe)
        self.assertIn("shop crosses in where load(), at lines 7-8 of shop/cli.py, calls save().", vibe)
        self.assertIn("worker crosses in where run(), at lines 3-4 of worker.py, calls save().", vibe)
        self.assertIn("save() is written to take path.", vibe)
        self.assertIn("crossings: load() -> save() at lines 7-8 of shop/cli.py, takes (path)", pair["pro_summary"])
        facts = {(f["text"], f["file"], tuple(f["lines"])) for f in pair["facts"]}
        self.assertIn(("save() is written to take path", "shop/store.py", (6, 9)), facts)
        self.assertLessEqual(set(pair["box_ids"]), set(self.packet["box_ids"]))

    def test_what_passes_comes_from_the_called_box_never_a_same_named_call(self):
        """An alias beside a same-named method: the parse resolves the box, not the call site, so no
        argument text is claimed; what passes is read from the resolved box's own definition."""
        files = {
            "helper.py": "class Store:\n    def __init__(self, path: str, mode='w'):\n        self.path = path\n\n"
                         "def save(path: str) -> bool:\n    return Store(path) is not None\n",
            "run.py": "from helper import save as persist\n\ndef main(cache):\n    cache.save(\"decoy.txt\")\n"
                      "    return persist(\"actual.txt\")\n\nif __name__ == \"__main__\":\n    main(None)\n",
            "other.py": "from helper import Store\n\ndef go():\n    return Store(\"b.txt\")\n\nif __name__ == \"__main__\":\n    go()\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_files(Path(tmp), files)
            packet = build(Path(tmp))
        pair = teach.pair_lesson(packet, teach.pair_id("python", "run", "python", "other"))
        said = " ".join([pair["vibe_summary"], pair["pro_summary"], *(f["text"] for f in pair["facts"])])
        self.assertNotIn("decoy", said)
        self.assertNotIn("actual.txt", said)
        # Only run reaches save(), so save() is run's own: the two meet at Store, which both build.
        self.assertIn("run crosses in where save(), at lines 5-6 of helper.py, builds Store.", pair["vibe_summary"])
        self.assertIn("other crosses in where go(), at lines 3-4 of other.py, builds Store.", pair["vibe_summary"])
        self.assertIn("Building Store runs its __init__, written to take path: str and mode (optional).", pair["vibe_summary"])

    def test_takes_reads_a_definition_and_says_nothing_when_it_is_not_in_the_box(self):
        sig = {"text": "def save(path: str, n=1, *rest, flag: bool = False, **kw) -> int:\n    return 1\n"}
        self.assertEqual(teach._takes(sig), {"takes": ["path: str", "n (optional)", "*rest", "flag: bool (optional)", "**kw"], "gives": "int"})
        self.assertEqual(teach._takes({"text": "def cut("}), {}, "text cut short claims nothing")
        self.assertEqual(teach._takes({"text": "@dataclass\nclass Row:\n    a: int\n"}), {}, "an __init__ not written in the class")
        self.assertEqual(teach._takes({"text": "class Row:\n    def __init__(self):\n        pass\n"}), {"takes": [], "gives": None})

    def test_a_javascript_pair_reads_what_passes_from_the_called_definition(self):
        files = {
            "lib.ts": "export function save(payload: string,\n  n = 2): boolean {\n  return true;\n}\n",
            "a.ts": 'import { save } from "./lib";\nexport function runA() {\n  return save("alpha");\n}\nrunA();\n',
            "b.ts": 'import { save } from "./lib";\nexport function runB() {\n  return save("beta");\n}\nrunB();\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_files(Path(tmp), files)
            packet = build(Path(tmp))
        pair = teach.pair_lesson(packet, teach.pair_id("javascript", "runA", "javascript", "runB"))
        self.assertEqual(pair["meet"], "lib.ts")
        self.assertIn("save() is written to take payload: string and n = 2 and give back boolean.", pair["vibe_summary"])
        self.assertIn("takes (payload: string, n = 2) -> boolean", pair["pro_summary"])
        self.assertIn("save() is written to take payload: string and n = 2 and give back boolean", [f["text"] for f in pair["facts"]])
        self.assertNotIn("alpha", pair["vibe_summary"] + pair["pro_summary"])
        js = lambda text, name, file="x.ts", **kw: teach._js_takes({"file": file, "text": text, "name": name, **kw})  # noqa: E731
        self.assertEqual(js("export class Store {\n  constructor(path: string) {}\n}", "Store"), {"takes": ["path: string"], "gives": None})
        self.assertEqual(js("const g = x => x", "g()", "x.js"), {"takes": ["x"], "gives": None})
        self.assertEqual(js("export class Bare {}", "Bare"), {}, "a constructor not written in the class")
        self.assertEqual(js("export function cut(a", "cut()", rest="the rest is in the file"), {}, "text cut short claims nothing")

    def test_a_typescript_this_parameter_is_not_something_callers_pass(self):
        """`this: Window` only types `this`; TypeScript erases it, so a caller never passes it (#9311)."""
        said = teach._js_takes({"file": "x.ts", "name": "onClick()", "text": "export function onClick(this: Window, ev: MouseEvent): void {}"})
        self.assertEqual(said, {"takes": ["ev: MouseEvent"], "gives": "void"})

    def test_only_the_real_constructor_says_what_building_a_class_takes(self):
        """A static, get or async method named constructor is an ordinary method, not what `new` runs (#9311)."""
        js = lambda text: teach._js_takes({"file": "x.ts", "name": "Store", "text": text})  # noqa: E731
        self.assertEqual(js("export class Store {\n  static constructor(a: number) { return a; }\n}"), {})
        self.assertEqual(js("class Store {\n  get constructor() { return 1; }\n}"), {})
        self.assertEqual(js("class Store {\n  static constructor(a) {}\n  constructor(path: string) {}\n}"), {"takes": ["path: string"], "gives": None})

    def test_text_that_is_not_the_box_own_definition_claims_nothing(self):
        """A box's text is whole lines: an inner callback, a wrapper call or another declarator on the line
        is not the box's own definition, so its parameters are not what callers pass (#9311)."""
        js = lambda text, name: teach._js_takes({"file": "x.tsx", "name": name, "text": text})  # noqa: E731
        self.assertEqual(js("save(x: string) { return [1].map((inner, i) => inner + i); }", "save()"), {}, "a method's inner callback")
        self.assertEqual(js("export const Field = forwardRef((props, ref) => null);", "Field()"), {}, "callers never pass ref")
        self.assertEqual(js("abstract class Shape {\n  area = (unit: string) => 0;\n}", "Shape"), {}, "a field's arrow function")
        self.assertEqual(js("const a = () => 1, b = (x) => x;", "b()"), {"takes": ["x"], "gives": None}, "its own declarator")
        self.assertEqual(js("const a = () => 1, b = (x) => x;", "a()"), {"takes": [], "gives": None})
        self.assertEqual(js("module.exports = function (req, res) {};", "default()"), {"takes": ["req", "res"], "gives": None})
        self.assertEqual(js("const ping: () => void = (only?: string): void => {};", "ping()"), {}, "callers see the declared type")
        self.assertEqual(js("const q = ((a: number) => a)!;", "q()"), {"takes": ["a: number"], "gives": None}, "(f)! is still f")

    def test_an_overloaded_typescript_function_shows_the_forms_callers_see(self):
        """Callers of an overloaded function see only its overload signatures, written above the box (#9311)."""
        files = {
            "lib.ts": ("export function pick(a: string): string;\n// numbers too\nexport function pick(this: Window, a: number): number;\n"
                       "export function pick(a: any): any {\n" + "  a;\n" * 45 + "  return a;\n}\n"),
            "a.ts": 'import { pick } from "./lib";\nexport function runA() {\n  return pick("a");\n}\nrunA();\n',
            "b.ts": 'import { pick } from "./lib";\nexport function runB() {\n  return pick(1);\n}\nrunB();\n',
        }
        with tempfile.TemporaryDirectory() as tmp:
            write_files(Path(tmp), files)
            packet = build(Path(tmp))
        pair = teach.pair_lesson(packet, teach.pair_id("javascript", "runA", "javascript", "runB"))
        self.assertIn("pick() is overloaded, written in 2 forms callers can use: one takes a: string and gives back string; "
                      "one takes a: number and gives back number.", pair["vibe_summary"])
        self.assertIn("overloaded: (a: string) -> string | (a: number) -> number", pair["pro_summary"])
        self.assertNotIn("a: any", pair["vibe_summary"] + pair["pro_summary"])
        cited = [f["lines"] for f in pair["facts"] if f["text"].startswith("pick() is overloaded")]
        self.assertEqual(cited, [[1, 51], [1, 51]], "cut-short implementation still lists the forms; citation covers the signatures")
        tree = lambda text: [[s["text"] for s in sigs] for sigs in javascript._overloads(javascript._tree(".ts", text.encode())).values()]  # noqa: E731
        self.assertEqual(tree("function f(a: string): void; function f(a: any) {}"), [["function f(a: string): void;"]], "same line")
        self.assertEqual(tree("function f(a: string): void;\nfunction g(a: any) {}\nfunction f(a: any) {}"), [], "another function between")
        ctor = teach._js_takes({"file": "x.ts", "name": "Store", "text": "class Store {\n  constructor(a: string);\n  constructor(a: any) {}\n}"})
        self.assertEqual(ctor, {"overloads": [{"takes": ["a: string"], "gives": None}]})

    def test_no_shared_code_says_plainly_that_no_path_was_found(self):
        none = teach.pair_lesson(self.packet, teach.pair_id("python", "worker", "python", "alone"))
        self.assertEqual((none["meet"], none["sides"], none["facts"]), ("", [], []))
        self.assertTrue(none["vibe_summary"].startswith("Meet Your Code found no parsed path between worker and alone"))
        said = {explain(self.packet, none["id"], style=s)["lesson"] for s in ANGLES}
        self.assertEqual(len(said), 5)
        self.assertEqual(check_teach_back(self.packet, none["id"], "they share a file")["verdict"], "not_checked")

    def test_five_offline_angles_and_practice_take_a_pair_like_a_lesson(self):
        said = [explain(self.packet, self.pair["id"], style=s) for s in ANGLES]
        self.assertEqual(len({r["lesson"] for r in said}), 5)
        for res in said:
            self.assertEqual(res["source"], "curriculum")
            self.assertNotIn(self.pair["vibe_summary"], res["lesson"])
            self.assertNotRegex(res["lesson"], r"[\w./-]+\.py:\d")
        back = check_teach_back(self.packet, self.pair["id"], "worker hands save a path")
        self.assertEqual((back["verdict"], back["right"], back["wrong"]), ("not_checked", [], []))
        self.assertIn("lines 6-9 of shop/store.py", [x["where"] for x in back["named"]])

    def test_an_unknown_or_self_pair_is_refused(self):
        for lid in ("pair:python:shop|python:shop", "pair:python:shop|python:nobody", "pair:javascript:shop|javascript:worker",
                    "pair:python:shop|worker", "pair:python:shopworker"):
            with self.assertRaisesRegex(PlanError, "unknown pair"):
                explain(self.packet, lid)

    def test_on_a_real_project_every_pair_walks_parsed_calls_into_the_file_where_they_meet(self):
        payload = overview.build(REPO_ROOT)
        packet = teach.from_overview(payload)
        met = 0
        for language, key in (("python", "components"), ("javascript", "js_components")):
            info = payload.get(key) or {}
            files = {s.get("file") or s["name"]: {m["id"] for m in s["members"]} for s in info.get("shared") or []}
            names = [c["name"] for c in info.get("components") or []]
            for a, b in itertools.permutations(names, 2):
                pair = teach.pair_lesson(packet, teach.pair_id(language, a, language, b))
                for side in pair["sides"]:
                    ids = [s["box_id"] for s in side["walk"]]
                    for x, y in itertools.pairwise(ids):
                        self.assertIn(y, payload["boxes"][x]["calls"], (pair["id"], x, y))
                    if ids:
                        self.assertIn(ids[-1], files[pair["meet"]], pair["id"])
                        self.assertFalse(set(ids[:-1]) & files[pair["meet"]], "the walk stops where it crosses in")
                met += bool(pair["meet"])
        self.assertGreater(met, 0, "the own repo must exercise pairs that meet")
        # A Python and a JavaScript component, even of one name: no parsed path, said plainly.
        py, js = payload["components"]["components"][0]["name"], payload["js_components"]["components"][0]["name"]
        mixed = teach.pair_lesson(packet, teach.pair_id("python", py, "javascript", js))
        self.assertEqual((mixed["meet"], mixed["sides"]), ("", []))
        self.assertIn("Meet Your Code does not follow calls from one language into the other", mixed["vibe_summary"])
        self.assertNotIn("can't call", mixed["vibe_summary"] + mixed["check_question"])
        self.assertEqual(len({explain(packet, mixed["id"], style=s)["lesson"] for s in ANGLES}), 5)


if __name__ == "__main__":
    unittest.main()

