"""Build meetyourcode.com into one static folder for `vercel deploy` (#9268).

Usage: uv run python site/build.py OUT_DIR [--runtime-dir DIR]

`/` and `/privacy/` come from site/public, `/blog/` and sitemap.xml from site/blog.py; `/try/` is
built by `meet_your_code.browser` from the same commit, so the hosted reader always matches the
code. The ~15 MB runtime is fetched and SHA-256-verified at build time (or read from --runtime-dir)
and never committed.
"""

import argparse
import shutil
import sys
from pathlib import Path

import blog

from meet_your_code import browser

SITE = Path(__file__).resolve().parent


def build(out_dir: Path, runtime_dir: Path | None = None) -> Path:
    """Write the whole site into `out_dir`; a rebuild overwrites files and reuses the verified runtime."""
    posts = blog.read_posts(SITE / "posts")  # first, so a malformed post fails before the slow runtime step
    shutil.copytree(SITE / "public", out_dir, dirs_exist_ok=True)
    shutil.copy2(SITE / "vercel.json", out_dir / "vercel.json")
    shutil.copy2(browser.PAGE_DIR / "fonts.css", out_dir / "fonts.css")
    browser.build(out_dir / "try", runtime_dir=runtime_dir)
    blog.build(out_dir, posts)
    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="site/build.py", description="Build meetyourcode.com into OUT_DIR.")
    parser.add_argument("out_dir", type=Path)
    parser.add_argument("--runtime-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    build(args.out_dir, runtime_dir=args.runtime_dir)
    print(f"site/build.py: wrote meetyourcode.com to {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
