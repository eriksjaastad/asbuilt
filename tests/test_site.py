"""meetyourcode.com's own pages (#9268): local links resolve, the install line is the tested one; the blog (#9273)."""

import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
PUBLIC = SITE / "public"
sys.path.insert(0, str(SITE))
import blog  # site/blog.py, imported the way site/build.py imports it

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

        for path in ("/", "/privacy/", "/blog/", "/blog/a-post/", "/blog/feed.xml", "/try/", "/try/repo.html",
                     "/try/runtime/pyodide.asm.wasm"):
            got = headers(path)
            for key in ("Strict-Transport-Security", "X-Content-Type-Options", "Referrer-Policy", "Content-Security-Policy"):
                self.assertIn(key, got, f"{path} lacks {key}")
        # Runtime file names carry no version, so a bump must reach returning visitors.
        self.assertNotIn("immutable", headers("/try/runtime/pyodide.asm.wasm").get("Cache-Control", ""))


POST = """title: Why "it works" isn't <enough>
description: What to check before you ship code you haven't read.
date: 2026-12-01
updated: 2026-12-03

<p>Body with <a href="/try/">a link</a>.</p>
"""


class Blog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.posts, self.out = Path(tmp.name, "posts"), Path(tmp.name, "out")
        self.posts.mkdir()
        self.out.mkdir()

    def write(self, slug, text=POST):
        (self.posts / f"{slug}.html").write_text(text, encoding="utf-8")

    def test_no_posts_builds_no_blog_and_a_sitemap_of_the_other_pages(self):
        blog.build(self.out, blog.read_posts(self.posts / "missing"))
        self.assertFalse((self.out / "blog").exists())
        locs = [e.text for e in ET.parse(self.out / "sitemap.xml").getroot().findall(".//{*}loc")]
        self.assertEqual(locs, [f"https://meetyourcode.com{p}" for p in blog.PAGES])

    def test_every_sitemap_page_exists_in_the_built_site(self):
        for path in blog.PAGES:
            self.assertTrue(path in BUILT_BY_BROWSER or (PUBLIC / path.lstrip("/") / "index.html").is_file(), path)

    def test_posts_get_pages_a_feed_and_sitemap_lastmod_newest_first(self):
        self.write("why-it-works")
        self.write("older", POST.replace("2026-12-01", "2026-11-20").replace("updated: 2026-12-03\n", ""))
        posts = blog.read_posts(self.posts)
        self.assertEqual([p.slug for p in posts], ["why-it-works", "older"])
        blog.build(self.out, posts)

        urls = {e.findtext("{*}loc"): e.findtext("{*}lastmod") for e in ET.parse(self.out / "sitemap.xml").getroot()}
        self.assertEqual(urls["https://meetyourcode.com/blog/why-it-works/"], "2026-12-03")
        self.assertEqual(urls["https://meetyourcode.com/blog/older/"], "2026-11-20")
        self.assertEqual(urls["https://meetyourcode.com/blog/"], "2026-12-03")

        channel = ET.parse(self.out / "blog" / "feed.xml").getroot().find("channel")
        items = channel.findall("item")
        self.assertEqual([i.findtext("link") for i in items],
                         ["https://meetyourcode.com/blog/why-it-works/", "https://meetyourcode.com/blog/older/"])
        self.assertEqual(items[0].findtext("title"), 'Why "it works" isn\'t <enough>')
        self.assertEqual(items[0].findtext("pubDate"), "Tue, 01 Dec 2026 12:00:00 +0000")

        index = (self.out / "blog" / "index.html").read_text(encoding="utf-8")
        page = (self.out / "blog" / "why-it-works" / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/blog/why-it-works/"', index)
        self.assertIn("<h1>Why &quot;it works&quot; isn&#x27;t &lt;enough&gt;</h1>", page)
        self.assertIn('<p>Body with <a href="/try/">a link</a>.</p>', page)
        self.assertIn('<link rel="canonical" href="https://meetyourcode.com/blog/why-it-works/" />', page)
        for html in (index, page):
            self.assertIn('<link rel="alternate" type="application/rss+xml" title="Meet Your Code blog" '
                          'href="/blog/feed.xml" />', html)
            self.assertEqual(re.findall(r"<script[^>]*>", html), ['<script src="/analytics.js" defer>'],
                             "blog pages load no other script")
            for ref in re.findall(r'(?:src|href)="(/[^"#]*)"', html):
                file = ref.lstrip("/") + ("index.html" if ref.endswith("/") else "")
                self.assertTrue((self.out / file).is_file() or (PUBLIC / file).is_file() or ref in BUILT_BY_BROWSER, ref)

    def test_a_malformed_post_fails_the_build_naming_the_file(self):
        cases = {
            "Bad_Slug": POST,
            "no-title": POST.replace("title:", "headline:"),
            "no-description": POST.replace("description: What to check before you ship code you haven't read.\n", ""),
            "bad-date": POST.replace("2026-12-01", "Dec 1"),
            "updated-before-date": POST.replace("2026-12-03", "2026-11-01"),
            "no-body": POST.split("\n\n")[0] + "\n",
        }
        for slug, text in cases.items():
            with self.subTest(slug):
                file = self.posts / f"{slug}.html"
                file.write_text(text, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, re.escape(file.name)):
                    blog.read_post(file)

    def test_the_landing_page_links_the_blog_exactly_when_a_post_exists(self):
        has_posts = bool(blog.read_posts(SITE / "posts"))
        landing = (PUBLIC / "index.html").read_text(encoding="utf-8")
        self.assertEqual('href="/blog/"' in landing, has_posts)


if __name__ == "__main__":
    unittest.main()
