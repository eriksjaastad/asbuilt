"""meetyourcode.com's blog (#9273): /blog/, one page per post, /blog/feed.xml, and the sitemap.

A post is one file in site/posts/<slug>.html: header lines (`title:`, `description:`, `date:`, plus
optional `updated:` and `draft: true|false`, dates as YYYY-MM-DD), a blank line, then the post body as
HTML. HTML rather than Markdown keeps the site free of a parser dependency. `read_posts` validates every
post file and skips `draft: true` posts by default; with no published posts the blog is not built at all,
so /blog/ never goes live empty, and the landing page links it once the first published post exists
(tests/test_site.py).
"""

import html
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from email.utils import format_datetime
from pathlib import Path

ORIGIN = "https://meetyourcode.com"
PAGES = ("/", "/try/", "/privacy/")  # every other page the sitemap lists; no lastmod, as they have no date
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FIELDS = {"title", "description", "date", "updated", "draft"}


@dataclass(frozen=True)
class Post:
    slug: str
    title: str
    description: str
    published: date
    updated: date
    body: str
    draft: bool = False

    @property
    def path(self) -> str:
        return f"/blog/{self.slug}/"


def read_post(file: Path) -> Post:
    """Parse one post file; a bad slug, unknown/repeated/missing field, bad draft flag, or bad date raises ValueError."""
    if not SLUG.fullmatch(file.stem):
        raise ValueError(f"{file.name}: file name must be a lowercase-hyphen slug")
    header, sep, body = file.read_text(encoding="utf-8").partition("\n\n")
    meta = {}
    for line in header.splitlines():
        key, colon, value = line.partition(":")
        name = key.strip()
        if not colon or name not in FIELDS or name in meta:
            raise ValueError(f"{file.name}: header line {line!r} is not one of {sorted(FIELDS)} or is repeated")
        meta[name] = value.strip()
    missing = {"title", "description", "date"} - {k for k, v in meta.items() if v}
    if not sep or missing or not body.strip():
        raise ValueError(f"{file.name}: needs title, description, date, a blank line and a body (missing {sorted(missing)})")
    if "draft" in meta and meta["draft"] not in {"true", "false"}:
        raise ValueError(f"{file.name}: draft must be 'true' or 'false', got {meta['draft']!r}")
    try:
        published = date.fromisoformat(meta["date"])
        updated = date.fromisoformat(meta.get("updated") or meta["date"])
    except ValueError as exc:
        raise ValueError(f"{file.name}: {exc}") from exc
    if updated < published:
        raise ValueError(f"{file.name}: updated {updated} is before date {published}")
    return Post(
        file.stem,
        meta["title"],
        meta["description"],
        published,
        updated,
        body.strip(),
        meta.get("draft") == "true",
    )


def read_posts(posts_dir: Path, include_drafts: bool = False) -> list[Post]:
    """Published posts (or all posts when `include_drafts` is true), newest first; every file is validated."""
    all_posts = [read_post(f) for f in sorted(posts_dir.glob("*.html"))] if posts_dir.is_dir() else []
    posts = [p for p in all_posts if include_drafts or not p.draft]
    return sorted(posts, key=lambda p: (p.published, p.slug), reverse=True)


def build(out_dir: Path, posts: list[Post]) -> None:
    """Write /blog/ and /blog/feed.xml when there are posts, and sitemap.xml always.

    out/blog/ is wholly generated, so it is rebuilt from scratch: a renamed or withdrawn post must not
    survive a rebuild into a reused output folder and be deployed again."""
    blog = out_dir / "blog"
    if blog.exists():
        shutil.rmtree(blog)  # governance: allow-delete DS001: build output this function generates, not source
    if posts:
        blog.mkdir(parents=True)
        (blog / "index.html").write_text(index_page(posts), encoding="utf-8")
        (blog / "feed.xml").write_text(feed(posts), encoding="utf-8")
        for post in posts:
            (blog / post.slug).mkdir(exist_ok=True)
            (blog / post.slug / "index.html").write_text(post_page(post), encoding="utf-8")
    (out_dir / "sitemap.xml").write_text(sitemap(posts), encoding="utf-8")


def sitemap(posts: list[Post]) -> str:
    rows = [f"  <url><loc>{ORIGIN}{p}</loc></url>" for p in PAGES]
    if posts:
        rows.append(f"  <url><loc>{ORIGIN}/blog/</loc><lastmod>{max(p.updated for p in posts)}</lastmod></url>")
        rows += [f"  <url><loc>{ORIGIN}{p.path}</loc><lastmod>{p.updated}</lastmod></url>" for p in posts]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def _rfc822(day: date) -> str:
    return format_datetime(datetime.combine(day, time(12), tzinfo=UTC))


def feed(posts: list[Post]) -> str:
    """RSS 2.0; each item carries the summary, not the whole post, so readers come to the page."""
    esc = html.escape
    items = "".join(
        f"    <item>\n      <title>{esc(p.title)}</title>\n      <link>{ORIGIN}{p.path}</link>\n"
        f"      <guid isPermaLink=\"true\">{ORIGIN}{p.path}</guid>\n      <pubDate>{_rfc822(p.published)}</pubDate>\n"
        f"      <description>{esc(p.description)}</description>\n    </item>\n"
        for p in posts)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n  <channel>\n'
            "    <title>Meet Your Code blog</title>\n"
            f"    <link>{ORIGIN}/blog/</link>\n"
            f'    <atom:link href="{ORIGIN}/blog/feed.xml" rel="self" type="application/rss+xml" />\n'
            "    <description>Understanding the code your AI wrote.</description>\n    <language>en</language>\n"
            f"    <lastBuildDate>{_rfc822(max(p.updated for p in posts))}</lastBuildDate>\n"
            f"{items}  </channel>\n</rss>\n")


def _day(day: date) -> str:
    return f'<time datetime="{day}">{day.day} {day:%B %Y}</time>'


def index_page(posts: list[Post]) -> str:
    esc = html.escape
    items = "\n".join(
        f'      <li><a href="{p.path}">{esc(p.title)}</a><p>{esc(p.description)}</p><p class="meta">{_day(p.published)}</p></li>'
        for p in posts)
    body = f"""    <h1>Blog</h1>
    <p class="lede">Notes on reading and explaining the code your AI wrote.</p>
    <ul class="posts">
{items}
    </ul>"""
    return _page("Blog — Meet Your Code", "Notes on reading and explaining the code your AI wrote.", "/blog/", body)


def post_page(post: Post) -> str:
    esc = html.escape
    when = _day(post.published)
    if post.updated != post.published:
        when += f" · updated {_day(post.updated)}"
    body = f"""    <article>
      <h1>{esc(post.title)}</h1>
      <p class="meta">{when}</p>
{post.body}
    </article>"""
    return _page(f"{esc(post.title)} — Meet Your Code", esc(post.description), post.path, body, og_type="article")


def _page(title: str, description: str, path: str, main: str, og_type: str = "website") -> str:
    """One blog page in the landing page's paper-and-ink look; `title` and `description` arrive escaped."""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
  <meta name="description" content="{description}" />
  <link rel="canonical" href="{ORIGIN}{path}" />
  <meta property="og:type" content="{og_type}" />
  <meta property="og:title" content="{title}" />
  <meta property="og:description" content="{description}" />
  <meta property="og:url" content="{ORIGIN}{path}" />
  <link rel="alternate" type="application/rss+xml" title="Meet Your Code blog" href="/blog/feed.xml" />
  <link rel="icon" type="image/svg+xml" href="/favicon.svg" />
  <link rel="stylesheet" href="/fonts.css" />
  <script src="/analytics.js" defer></script>
  <style>
    :root {{ --paper: #f6f1e7; --ink: #2b2925; --ink-soft: #5b564d; --rule: #cfc6b6; --accent: #2f5fb3; --board: #27332e; --chalk: #f1ede3; }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    html {{ -webkit-text-size-adjust: 100%; }}
    body {{ margin: 0; background-color: var(--paper); color: var(--ink); font-family: "Atkinson Hyperlegible", -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; font-size: 1.1rem; line-height: 1.65;
      background-image: url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='p'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' stitchTiles='stitch'/><feColorMatrix values='0 0 0 0 0.30  0 0 0 0 0.28  0 0 0 0 0.24  0 0 0 0.07 0'/></filter><rect width='100%' height='100%' filter='url(%23p)'/></svg>"); }}
    header, main, footer {{ max-width: 44rem; margin: 0 auto; padding-left: 1rem; padding-right: 1rem; }}
    header {{ padding-top: 1.25rem; padding-bottom: 1rem; }}
    .brand {{ font-family: "Kalam", cursive; font-weight: 700; font-size: 1.5rem; color: var(--ink); text-decoration: none; }}
    main {{ padding-top: 1.5rem; padding-bottom: 3rem; overflow-wrap: anywhere; }}
    h1, h2, h3 {{ font-family: "Kalam", cursive; font-weight: 700; line-height: 1.15; }}
    h1 {{ font-size: clamp(2rem, 6vw, 2.8rem); margin: 0 0 0.5rem; }}
    h2 {{ font-size: 1.6rem; margin: 2.2rem 0 0.5rem; }}
    h3 {{ font-size: 1.3rem; margin: 1.6rem 0 0.4rem; }}
    a {{ color: var(--accent); }}
    a:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 3px; }}
    p, li {{ color: var(--ink-soft); }}
    .lede {{ font-size: 1.25rem; }}
    .meta {{ font-size: 0.95rem; margin-top: 0; }}
    .posts {{ list-style: none; padding: 0; }}
    .posts li {{ border-top: 2px dashed var(--rule); padding: 1.2rem 0 0.2rem; }}
    .posts a {{ font-family: "Kalam", cursive; font-weight: 700; font-size: 1.45rem; text-decoration: none; }}
    .posts p {{ margin: 0.3rem 0; }}
    img, svg, video {{ max-width: 100%; height: auto; }}
    pre {{ background: var(--board); color: var(--chalk); padding: 1rem; border-radius: 6px; overflow-x: auto; font-size: 0.95rem; }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.92em; }}
    blockquote {{ margin: 1.2rem 0; padding-left: 1rem; border-left: 4px solid var(--rule); }}
    footer {{ border-top: 2px dashed var(--rule); padding-top: 1rem; padding-bottom: 2.5rem; font-size: 0.95rem; color: var(--ink-soft); }}
  </style>
</head>
<body>
  <header><a class="brand" href="/">Meet Your Code</a></header>
  <main>
{main}
  </main>
  <footer><a href="/blog/">Blog</a> · <a href="/blog/feed.xml">RSS feed</a> · <a href="/try/">Try it on your code</a> · <a href="/privacy/">Privacy</a></footer>
</body>
</html>
"""
