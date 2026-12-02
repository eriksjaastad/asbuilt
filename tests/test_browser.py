"""Tests for the static browser-only site builder (`meet_your_code.browser`)."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from meet_your_code import browser
from meet_your_code.state import PlanError


def _populate_fake_runtime(folder: Path) -> list[dict]:
    """Create deterministic synthetic runtime files in `folder` and return matching `RUNTIME_FILES` specs."""
    folder.mkdir(parents=True, exist_ok=True)
    specs = []
    for entry in browser.RUNTIME_FILES:
        payload = f"synthetic-{entry['name']}".encode("utf-8")
        (folder / entry["name"]).write_bytes(payload)
        specs.append(
            {
                "name": entry["name"],
                "url": entry["url"],
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        )
    return specs


class BrowserBuildTest(unittest.TestCase):
    def test_page_skips_exactly_the_folders_the_cli_skips_for_every_language(self):
        """browser.js keeps its own copy of the rule; a folder it drops silently loses charted code."""
        import re

        from meet_your_code import built, javascript

        js = (browser.PAGE_DIR / "browser.js").read_text(encoding="utf-8")
        block = re.search(r"export const SKIPPED_DIRS = new Set\(\[(.*?)\]\)", js, re.DOTALL).group(1)
        self.assertEqual(set(re.findall(r'"([^"]+)"', block)), set(built._SKIP_DIRS))
        only_js = re.search(r"const JS_ONLY_SKIPPED = new Set\(\[(.*?)\]\)", js, re.DOTALL).group(1)
        self.assertEqual(set(re.findall(r'"([^"]+)"', only_js)), javascript.SKIP - built._SKIP_DIRS)

    def test_bundle_python_sources_includes_only_allowlisted_modules(self):
        bundled = browser.bundle_python_sources()
        self.assertEqual(tuple(bundled.keys()), browser.PYTHON_MODULES)
        for name, text in bundled.items():
            self.assertTrue(name.endswith(".py"), name)
            self.assertGreater(len(text), 0, name)
        self.assertNotIn("server.py", bundled)
        self.assertNotIn("cli.py", bundled)

    def test_render_index_html_injects_overview_styles_and_locks_csp_to_self(self):
        html = browser.render_index_html().decode("utf-8")
        self.assertNotIn("/* __OVERVIEW_STYLES__ */", html)
        self.assertIn("--paper: #f6f1e7;", html)
        self.assertIn('font-family: "Atkinson Hyperlegible"', html)
        self.assertIn('font-family: "Kalam"', html)
        self.assertIn("font-src 'self' data:;", html)
        self.assertIn("connect-src 'self'", html)
        self.assertIn("form-action 'none'", html)
        self.assertIn('id="pick-folder"', html)
        self.assertIn('id="folder-input"', html)
        self.assertIn("webkitdirectory", html)

    def test_only_the_repository_page_may_reach_github(self):
        """The folder page promises nothing leaves the computer; only repo.html talks to GitHub."""
        import re

        def connect_src(html):
            return re.search(r"connect-src ([^;]+);", html).group(1).split()

        folder = browser.render_index_html().decode("utf-8")
        repo = browser.render_index_html("repo.html").decode("utf-8")
        self.assertEqual(connect_src(folder), ["'self'"])
        self.assertEqual(
            connect_src(repo), ["'self'", "https://api.github.com", "https://raw.githubusercontent.com"]
        )
        self.assertNotIn("/* __OVERVIEW_STYLES__ */", repo)
        self.assertIn('id="repo-form"', repo)
        self.assertIn('src="./repo.js"', repo)
        with tempfile.TemporaryDirectory() as tmp:
            browser.write_app_files(Path(tmp) / "site")
            self.assertTrue((Path(tmp) / "site" / "repo.html").is_file())
            self.assertTrue((Path(tmp) / "site" / "repo.js").is_file())

    def test_a_rebuild_removes_the_bundle_named_before_the_rename(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = Path(tmp) / "site"
            site.mkdir()
            (site / "asbuilt_src.json").write_text("{}")
            browser.write_app_files(site)
            self.assertFalse((site / "asbuilt_src.json").exists())
            self.assertTrue((site / "meet_your_code_src.json").is_file())

    def test_verify_sha256_accepts_exact_digest_and_refuses_mismatch(self):
        data = b"wasm-bytes"
        good = hashlib.sha256(data).hexdigest()
        browser.verify_sha256(data, good, "sample.wasm")
        with self.assertRaisesRegex(PlanError, "sample.wasm: sha256 mismatch"):
            browser.verify_sha256(data + b"!", good, "sample.wasm")

    def test_build_writes_complete_static_site_and_is_safe_to_run_twice(self):
        with tempfile.TemporaryDirectory() as tmp:
            rt_src = Path(tmp, "rt_cache")
            out_dir = Path(tmp, "site")
            fake_specs = _populate_fake_runtime(rt_src)
            with mock.patch.object(browser, "RUNTIME_FILES", tuple(fake_specs)):
                browser.build(out_dir, runtime_dir=rt_src)
                # Running build a second time is idempotent and re-verifies existing files.
                browser.build(out_dir, runtime_dir=rt_src)

            for top_file in ("index.html", "overview.js", "annotated.js", "browser.js", "browser_worker.js", "meet_your_code_src.json"):
                self.assertTrue((out_dir / top_file).is_file(), top_file)
            loaded_src = json.loads((out_dir / "meet_your_code_src.json").read_text(encoding="utf-8"))
            self.assertEqual(set(loaded_src), set(browser.PYTHON_MODULES))
            for spec in fake_specs:
                built_rt = out_dir / "runtime" / spec["name"]
                self.assertTrue(built_rt.is_file(), spec["name"])
                self.assertEqual(hashlib.sha256(built_rt.read_bytes()).hexdigest(), spec["sha256"])

    def test_tampered_runtime_file_or_invalid_out_dir_fails_honestly(self):
        with tempfile.TemporaryDirectory() as tmp:
            rt_src = Path(tmp, "rt_bad")
            fake_specs = _populate_fake_runtime(rt_src)
            (rt_src / fake_specs[0]["name"]).write_bytes(b"corrupted-bytes")
            out_dir = Path(tmp, "site")
            with mock.patch.object(browser, "RUNTIME_FILES", tuple(fake_specs)):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    code = browser.main([str(out_dir), "--runtime-dir", str(rt_src)])
                self.assertEqual(code, 2)
                self.assertIn("sha256 mismatch", err.getvalue())

            # Refuses writing onto an existing regular file or inside src/meet_your_code.
            existing_file = Path(tmp, "not_a_dir.txt")
            existing_file.write_text("hi", encoding="utf-8")
            err2 = io.StringIO()
            with contextlib.redirect_stderr(err2):
                self.assertEqual(browser.main([str(existing_file)]), 2)
            self.assertIn("existing file", err2.getvalue())

            with self.assertRaisesRegex(PlanError, "refuses to write inside src/meet_your_code"):
                browser.write_app_files(browser.SRC_DIR / "nested_out")


if __name__ == "__main__":
    unittest.main()
