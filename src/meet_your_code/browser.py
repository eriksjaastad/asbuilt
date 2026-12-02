"""Build a self-contained static browser-only Meet Your Code site (`D-028`, `#9219`).

Usage: python -m meet_your_code.browser OUT_DIR [--runtime-dir DIR]

Produces a static directory at `OUT_DIR` that runs Meet Your Code's Python and
JavaScript/TypeScript parsers, component finder, and teaching curriculum
entirely inside the user's browser tab via a Web Worker (Pyodide +
web-tree-sitter WASM). A user picks a project folder locally; no server
executes code and no files or filenames are uploaded. Once loaded it works with the internet off.
The page's `<meta>` CSP (`connect-src 'self'`) covers the page, not its module worker; the
worker sends nothing, and tests/browser_runtime.test.js charts a project offline to prove it.

Version skew, kept honest by tests/browser_runtime.test.js: Python is parsed with Pyodide's
tree-sitter 0.23.2 / tree-sitter-python 0.23.4 (the CLI pins 0.26.0 / 0.25.0), and JS/TS through
web-tree-sitter 0.25.3 with the CLI's grammar versions. Bumping any of them needs that test rerun.

Every WebAssembly and runtime asset is verified against its pinned SHA-256
digest before being written atomically into `OUT_DIR/runtime/`.
"""

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

from meet_your_code import output
from meet_your_code.connections import _NoRedirect
from meet_your_code.state import PlanError

SRC_DIR = Path(__file__).resolve().parent
PAGE_DIR = SRC_DIR / "page"
DOWNLOAD_TIMEOUT = 60
MAX_RUNTIME_ASSET_BYTES = 64 * 1024 * 1024

# Exact pure-Python modules mounted into Pyodide's in-memory `/meet_your_code_pkg/meet_your_code/` package.
PYTHON_MODULES = (
    "__init__.py",
    "annotate.py",
    "built.py",
    "compare.py",
    "components.py",
    "connections.py",
    "javascript.py",
    "marks.py",
    "output.py",
    "overview.py",
    "packages.py",
    "plain.py",
    "plan.py",
    "security.py",
    "state.py",
    "teach.py",
    "teacher.py",
    "why.py",
)

# Pinned Pyodide 0.29.5 + web-tree-sitter 0.25.3 + grammar WASM binaries, verified by SHA-256.
RUNTIME_FILES = (
    {
        "name": "pyodide.mjs",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.mjs",
        "sha256": "510ca14305230018f50c40fb81be673afd68080e70ce7733fcce6600dd6a1714",
    },
    {
        "name": "pyodide.asm.js",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.asm.js",
        "sha256": "356c42f69e1695397e9d8670bd3c2e678248cde76e18bdae1731e848537b47d7",
    },
    {
        "name": "pyodide.asm.wasm",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide.asm.wasm",
        "sha256": "54309a5a2cfd757b1f0fdbc9093c92503f7b341500110329d932487183912718",
    },
    {
        "name": "python_stdlib.zip",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/python_stdlib.zip",
        "sha256": "831fd1e535084b972f87c6a35275de3d236efd5166f5e77ce89497710635e73c",
    },
    {
        "name": "pyodide-lock.json",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/pyodide-lock.json",
        "sha256": "14d2c2dba101277999e17135e653d8f15389ad1437f53eae213bf0c3cdff723d",
    },
    {
        "name": "tree_sitter-0.23.2-cp313-cp313-pyemscripten_2025_0_wasm32.whl",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/tree_sitter-0.23.2-cp313-cp313-pyemscripten_2025_0_wasm32.whl",
        "sha256": "2eda605b7e16664fc049e07abc003288b9ddf30cfa32c79eca5561da5f85609b",
    },
    {
        "name": "tree_sitter_python-0.23.4-cp39-abi3-pyemscripten_2025_0_wasm32.whl",
        "url": "https://cdn.jsdelivr.net/pyodide/v0.29.5/full/tree_sitter_python-0.23.4-cp39-abi3-pyemscripten_2025_0_wasm32.whl",
        "sha256": "3784b1d1299bc29c348549d5eb24445ccf1ce3fd6a3323ed61e3c60f0ba1e279",
    },
    {
        "name": "tree-sitter.js",
        "url": "https://cdn.jsdelivr.net/npm/web-tree-sitter@0.25.3/tree-sitter.js",
        "sha256": "219ac2da43ef53d37657bbf8ee5e6020eb31d6327f2916350a4d32e1068fe546",
    },
    {
        "name": "tree-sitter.wasm",
        "url": "https://cdn.jsdelivr.net/npm/web-tree-sitter@0.25.3/tree-sitter.wasm",
        "sha256": "9995c9d35c03aed830bf9ebbbbc234cc6e711051fa686febe9ecb48877ad6ae1",
    },
    {
        "name": "tree-sitter-javascript.wasm",
        "url": "https://cdn.jsdelivr.net/npm/tree-sitter-javascript@0.25.0/tree-sitter-javascript.wasm",
        "sha256": "5fb488d0cabb4775a594bab85682de5ad6ce83c0d6ac997a9f82dd084d571240",
    },
    {
        "name": "tree-sitter-typescript.wasm",
        "url": "https://cdn.jsdelivr.net/npm/tree-sitter-typescript@0.23.2/tree-sitter-typescript.wasm",
        "sha256": "778025db5a8be0e70f8ccc3671e486dfeddd048c25d9e8a70c26de2e1bf6f97d",
    },
    {
        "name": "tree-sitter-tsx.wasm",
        "url": "https://cdn.jsdelivr.net/npm/tree-sitter-typescript@0.23.2/tree-sitter-tsx.wasm",
        "sha256": "79e5da75ea62855a0cd67177685f0164eac87d5f630b3cbe1e0a099751ad30f8",
    },
)

_STYLE_BLOCK_RE = re.compile(r"<style>(.*?)</style>", re.DOTALL)
_STYLE_PLACEHOLDER = "/* __OVERVIEW_STYLES__ */"


def verify_sha256(data: bytes, expected_hex: str, label: str) -> None:
    """Raise `PlanError` unless `data`'s SHA-256 hex digest matches `expected_hex`."""
    actual = hashlib.sha256(data).hexdigest()
    if actual != expected_hex:
        raise PlanError(f"{label}: sha256 mismatch (expected {expected_hex}, got {actual})")


def bundle_python_sources() -> dict[str, str]:
    """Return `{module_filename: utf8_source}` for the allowlisted `PYTHON_MODULES`."""
    bundle: dict[str, str] = {}
    for name in PYTHON_MODULES:
        path = SRC_DIR / name
        if not path.is_file():
            raise PlanError(f"{name} is missing from {SRC_DIR}")
        bundle[name] = path.read_text(encoding="utf-8")
    return bundle


def render_index_html(template_name: str = "browser.html") -> bytes:
    """Render a static page by splicing `fonts.css` and `overview.html`'s stylesheet into `template_name`."""
    fonts_path = PAGE_DIR / "fonts.css"
    if not fonts_path.is_file():
        raise PlanError("fonts.css is missing from src/meet_your_code/page")
    fonts_css = fonts_path.read_text(encoding="utf-8")
    overview_html = (PAGE_DIR / "overview.html").read_text(encoding="utf-8")
    match = _STYLE_BLOCK_RE.search(overview_html)
    if match is None:
        raise PlanError("overview.html is missing its <style> block")
    template = (PAGE_DIR / template_name).read_text(encoding="utf-8")
    if _STYLE_PLACEHOLDER not in template:
        raise PlanError(f"{template_name} is missing the overview style placeholder")
    combined_css = f"\n{fonts_css}\n{match.group(1)}"
    rendered = template.replace(_STYLE_PLACEHOLDER, combined_css, 1)
    return rendered.encode("utf-8")


def _check_out_dir(out_dir: Path) -> Path:
    """Validate `out_dir` is not an existing file, symlink, or inside `src/meet_your_code`."""
    if out_dir.is_symlink():
        raise PlanError(f"{out_dir.name}: output path cannot be a symlink")
    if out_dir.exists() and not out_dir.is_dir():
        raise PlanError(f"{out_dir.name}: output path is an existing file, not a folder")
    resolved = out_dir.resolve()
    if resolved == SRC_DIR or SRC_DIR in resolved.parents:
        raise PlanError(f"{out_dir.name}: refuses to write inside src/meet_your_code")
    return out_dir


def write_app_files(out_dir: Path) -> None:
    """Write `index.html`, `repo.html`, their scripts, and `meet_your_code_src.json` into `out_dir`."""
    target = _check_out_dir(Path(out_dir))
    target.mkdir(parents=True, exist_ok=True)
    output.write_atomic(target / "index.html", render_index_html())
    # The public-repository page: same reader, plus GitHub in its CSP; the folder page never gets it.
    output.write_atomic(target / "repo.html", render_index_html("repo.html"))
    for asset in ("overview.js", "annotated.js", "code.js", "shapes.js", "browser.js", "browser_worker.js", "repo.js"):
        src = PAGE_DIR / asset
        if not src.is_file():
            raise PlanError(f"{asset} is missing from {PAGE_DIR}")
        output.write_atomic(target / asset, src.read_bytes())
    src_bytes = (json.dumps(bundle_python_sources(), ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    output.write_atomic(target / "meet_your_code_src.json", src_bytes)
    # A folder built before the rename (D-029) holds the old bundle; nothing loads it any more.
    (target / "asbuilt_src.json").unlink(missing_ok=True)  # governance: allow-delete DS001: removes only the pre-rename bundle this same builder wrote into its own output folder


def _fetch_url(url: str) -> bytes:
    """Download `url` over HTTPS without redirects and return its bytes, or raise `PlanError`."""
    if not url.startswith("https://"):
        raise PlanError(f"refuses non-HTTPS runtime URL: {url}")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(url, timeout=DOWNLOAD_TIMEOUT) as resp:
            data = resp.read(MAX_RUNTIME_ASSET_BYTES + 1)
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        raise PlanError(f"could not download {url}: HTTP {code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PlanError(f"could not download {url}: {exc}") from None
    if len(data) > MAX_RUNTIME_ASSET_BYTES:
        raise PlanError(f"runtime asset exceeds {MAX_RUNTIME_ASSET_BYTES} bytes: {url}")
    return data


def _load_runtime_asset(entry: dict, runtime_dir: Path | None) -> bytes:
    """Read and SHA-256-verify one `RUNTIME_FILES` `entry` from `runtime_dir` or its pinned HTTPS URL."""
    name = entry["name"]
    if runtime_dir is not None:
        local_path = Path(runtime_dir) / name
        if not local_path.is_file() or local_path.is_symlink():
            raise PlanError(f"{name}: missing from runtime folder {runtime_dir}")
        try:
            raw = local_path.read_bytes()
        except OSError as exc:
            raise PlanError(f"{name}: could not read from {runtime_dir}: {exc.strerror or exc}") from None
    else:
        raw = _fetch_url(entry["url"])
    verify_sha256(raw, entry["sha256"], name)
    return raw


def build(out_dir: Path, runtime_dir: Path | None = None) -> Path:
    """Build the complete static browser-only site at `out_dir`, verifying every runtime file by SHA-256."""
    target = _check_out_dir(Path(out_dir))
    if runtime_dir is not None and not Path(runtime_dir).is_dir():
        raise PlanError(f"{Path(runtime_dir).name}: runtime folder does not exist")
    write_app_files(target)
    rt_out = target / "runtime"
    rt_out.mkdir(parents=True, exist_ok=True)
    for entry in RUNTIME_FILES:
        dest = rt_out / entry["name"]
        if dest.is_file() and not dest.is_symlink():
            existing = dest.read_bytes()
            if hashlib.sha256(existing).hexdigest() == entry["sha256"]:
                continue
        raw = _load_runtime_asset(entry, runtime_dir)
        output.write_atomic(dest, raw)
    return target


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: build the static browser-only Meet Your Code site into `OUT_DIR`."""
    parser = argparse.ArgumentParser(
        prog="python -m meet_your_code.browser",
        description="Build a static, zero-upload browser-only Meet Your Code site into OUT_DIR.",
    )
    parser.add_argument("out_dir", type=Path, help="destination folder for the static site")
    parser.add_argument(
        "--runtime-dir",
        type=Path,
        default=None,
        help="optional local folder holding pre-downloaded Pyodide and WASM runtime files",
    )
    args = parser.parse_args(argv)
    try:
        build(args.out_dir, runtime_dir=args.runtime_dir)
    except (PlanError, OSError) as exc:
        return output.fail("meet_your_code.browser", exc)
    print(f"meet_your_code.browser: wrote static browser site to {args.out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
