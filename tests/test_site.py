"""meetyourcode.com's own pages (#9268): local links resolve, the install line is the tested one."""

import json
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
PUBLIC = SITE / "public"
BUILT_BY_BROWSER = {"/try/", "/try/repo.html", "/fonts.css"}  # written by site/build.py, not kept in public/
INSTALL = (
    "curl -LsSf https://astral.sh/uv/install.sh | sh &amp;&amp; ~/.local/bin/uvx --from "
    "https://github.com/eriksjaastad/meet-your-code/archive/refs/heads/main.zip meet-your-code --open ~/path/to/your/project"
)


class SitePages(unittest.TestCase):
    def test_every_local_link_is_absolute_and_exists(self):
        for page in (PUBLIC / "index.html", PUBLIC / "privacy" / "index.html"):
            html = page.read_text(encoding="utf-8")
            refs = re.findall(r'(?:src|href)="([^"#]+)"', html)
            for ref in (r for r in refs if not r.startswith(("http://", "https://", "mailto:"))):
                self.assertTrue(ref.startswith("/"), f"{page.name}: {ref} is relative")
                path = ref.split("?", 1)[0]
                if path in BUILT_BY_BROWSER:
                    continue
                target = PUBLIC / path.lstrip("/")
                self.assertTrue((target / "index.html" if path.endswith("/") else target).is_file(), f"{ref} has no file")

    def test_the_landing_page_shows_the_tested_one_line_install(self):
        html = (PUBLIC / "index.html").read_text(encoding="utf-8")
        self.assertIn(f"<pre><code>{INSTALL}</code></pre>", html)
        self.assertNotIn("git clone", html)

    def test_try_pages_get_no_analytics_and_keep_their_own_csp(self):
        rules = json.loads((SITE / "vercel.json").read_text(encoding="utf-8"))["headers"]

        def csp(path):
            found = [h["value"] for r in rules if re.fullmatch(r["source"], path)
                     for h in r["headers"] if h["key"] == "Content-Security-Policy"]
            self.assertEqual(len(found), 1, f"{path} must get exactly one CSP")
            return found[0]

        self.assertIn("googletagmanager", csp("/"))
        for path in ("/try/", "/try/index.html", "/try/browser_worker.js"):
            self.assertIn("connect-src 'self';", csp(path))
            self.assertNotIn("google", csp(path))
        self.assertIn("https://api.github.com", csp("/try/repo.html"))
        self.assertIn("frame-ancestors 'none'", csp("/try/repo.html"))

    def test_every_page_gets_the_security_headers_and_runtime_is_not_cached_forever(self):
        rules = json.loads((SITE / "vercel.json").read_text(encoding="utf-8"))["headers"]

        def headers(path):
            return {h["key"]: h["value"] for r in rules if re.fullmatch(r["source"], path) for h in r["headers"]}

        for path in ("/", "/privacy/", "/try/", "/try/repo.html", "/try/runtime/pyodide.asm.wasm"):
            got = headers(path)
            for key in ("Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy", "Content-Security-Policy"):
                self.assertIn(key, got, f"{path} lacks {key}")
        # Runtime file names carry no version, so a bump must reach returning visitors.
        self.assertNotIn("immutable", headers("/try/runtime/pyodide.asm.wasm").get("Cache-Control", ""))


if __name__ == "__main__":
    unittest.main()
