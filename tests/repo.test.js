// The public-GitHub-repository page's reader: which names it accepts, which files it downloads
// (the same rules as a picked folder), and what it says when GitHub refuses.

import assert from "node:assert/strict";
import test from "node:test";
import { MAX_FILE_BYTES } from "../src/meet_your_code/page/browser.js";
import { FETCH_TIMEOUT_MS, MAX_FILES, fetchRepo, mountRepoApp, parseRepo } from "../src/meet_your_code/page/repo.js";

test("parseRepo accepts owner/name and github.com links, and nothing else", () => {
  assert.equal(parseRepo("psf/requests"), "psf/requests");
  assert.equal(parseRepo("  https://github.com/psf/requests/tree/main/src  "), "psf/requests");
  assert.equal(parseRepo("github.com/psf/requests.git"), "psf/requests");
  assert.equal(parseRepo("https://github.com/psf/requests?tab=readme"), "psf/requests");
  for (const bad of ["", "psf", "psf/", "../etc/passwd", "a b/c", "https://gitlab.com/x/y", "psf/requests%2F..", ".x/y"]) {
    assert.equal(parseRepo(bad), null, bad);
  }
});

function fakeGitHub(tree, { status = 200, headers = {}, files = {}, truncated = false } = {}) {
  const asked = [];
  const fetchFn = async (url) => {
    asked.push(url);
    const reply = (code, body, extra = {}) => ({
      ok: code >= 200 && code < 300,
      status: code,
      headers: new Map(Object.entries({ ...headers, ...extra })),
      json: async () => body,
      arrayBuffer: async () => new TextEncoder().encode(body).buffer,
    });
    if (url === "https://api.github.com/repos/o/app") return status === 200 ? reply(200, { default_branch: "dev main/x" }) : reply(status, {});
    if (url.startsWith("https://api.github.com/repos/o/app/git/trees/")) return reply(200, { tree, truncated });
    const path = decodeURIComponent(url.replace("https://raw.githubusercontent.com/o/app/dev%20main/x/", ""));
    return path in files ? reply(200, files[path]) : reply(404, "");
  };
  fetchFn.asked = asked;
  return fetchFn;
}

const blob = (path, size = 10) => ({ type: "blob", path, size });

test("fetchRepo downloads exactly what the folder page would read, and names what it skipped", async () => {
  const fetchFn = fakeGitHub(
    [
      blob("app.py"),
      blob("vendor/helpers.py"),
      blob("web/a b#1.js"),
      blob("node_modules/x/index.js"),
      blob("tests/test_app.py"),
      blob(".github/workflows/ci.py"),
      blob("README.md"),
      blob("big.js", MAX_FILE_BYTES + 1),
      blob("gone.py"),
      { type: "tree", path: "web" },
    ],
    { files: { "app.py": "import os\n", "vendor/helpers.py": "X = 1\n", "web/a b#1.js": "export const a = 1;\n" } },
  );
  const got = await fetchRepo("o/app", { fetchFn });
  assert.deepEqual(got.files.map((f) => f.path), ["app.py", "vendor/helpers.py", "web/a b#1.js"]);
  assert.deepEqual(got.skippedDirs, ["node_modules", "tests"]);
  assert.deepEqual(got.unreadFiles, [
    "big.js: larger than 512 KB, so not read in the browser",
    "gone.py: could not download from GitHub (HTTP 404)",
  ]);
  assert.equal(got.folderName, "app");
  assert.equal(got.hasGit, true, "a GitHub repository has history the browser cannot read: never say it has none");
  // Branch and path segments are escaped, so a space or # in a name can't change the URL.
  // A slash in the branch stays a path separator, as raw.githubusercontent.com expects.
  assert.ok(fetchFn.asked.includes("https://raw.githubusercontent.com/o/app/dev%20main/x/web/a%20b%231.js"));
  assert.ok(!fetchFn.asked.some((u) => u.includes("node_modules") || u.includes("big.js")));
});

test("fetchRepo says when GitHub listed only part of a repository, or there were too many files", async () => {
  const many = Array.from({ length: MAX_FILES + 2 }, (_, i) => blob(`m${String(i).padStart(4, "0")}.py`));
  const got = await fetchRepo("o/app", { fetchFn: fakeGitHub(many, { truncated: true }) });
  assert.ok(got.unreadFiles.includes("GitHub listed only part of this repository (it is very large), so some files were not read"));
  assert.ok(got.unreadFiles.includes(`m${String(MAX_FILES).padStart(4, "0")}.py: past the first ${MAX_FILES} files, so not read in the browser`));
});

test("fetchRepo explains a private or missing repository and a used-up rate limit in plain words", async () => {
  await assert.rejects(fetchRepo("o/app", { fetchFn: fakeGitHub([], { status: 404 }) }), /only read public repositories/);
  await assert.rejects(
    fetchRepo("o/app", { fetchFn: fakeGitHub([], { status: 403, headers: { "X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1767225600" } }) }),
    /60 lookups an hour .* Try again after /,
  );
  // A 403 with quota left is some other refusal: never blame the rate limit for it.
  await assert.rejects(
    fetchRepo("o/app", { fetchFn: fakeGitHub([], { status: 403, headers: { "X-RateLimit-Remaining": "41" } }) }),
    (err) => /refused this request \(HTTP 403\)/.test(err.message) && !/lookups/.test(err.message),
  );
});

// A promise that settles only when `signal` aborts, as a request GitHub never answers would.
const stall = (signal) => new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)));

test("fetchRepo gives up on a GitHub request that never answers, keeping the files that came", { timeout: 5000 }, async () => {
  assert.equal(FETCH_TIMEOUT_MS, 30_000);
  const ms = 50;
  const started = Date.now();
  // The repository lookup or the file list never answers: a plain message, not a page waiting forever.
  for (const stuck of [(url) => url.endsWith("/repos/o/app"), (url) => url.includes("/git/trees/")]) {
    const base = fakeGitHub([blob("app.py")], { files: { "app.py": "X = 1\n" } });
    const fetchFn = (url, opts) => (stuck(url) ? stall(opts.signal) : base(url, opts));
    await assert.rejects(fetchRepo("o/app", { fetchFn, timeoutMs: ms }), /did not answer within 0 seconds/);
  }
  // One file never answers and another's body never finishes: both are named, the rest is kept.
  const base = fakeGitHub([blob("app.py"), blob("slow.py"), blob("body.py")], { files: { "app.py": "X = 1\n", "body.py": "Y = 2\n" } });
  const fetchFn = async (url, opts) => {
    if (url.endsWith("/slow.py")) return stall(opts.signal);
    const res = await base(url, opts);
    return url.endsWith("/body.py") ? { ...res, arrayBuffer: () => stall(opts.signal) } : res;
  };
  const got = await fetchRepo("o/app", { fetchFn, timeoutMs: ms });
  assert.deepEqual(got.files.map((f) => f.path), ["app.py"]);
  assert.equal(got.unreadFiles.length, 2, got.unreadFiles.join("\n"));
  assert.ok(got.unreadFiles.every((u) => /^(slow|body)\.py: could not download from GitHub \(.*time/i.test(u)), got.unreadFiles.join("\n"));
  assert.ok(Date.now() - started < 2000, "every stalled request ended near its limit");
});

function fakePage(search) {
  const el = () => ({ innerHTML: "", textContent: "", value: "", addEventListener() {} });
  const els = { "repo-form": el(), "repo-input": el(), "runtime-status": el(), "repo-share": el(), "overview-root": el() };
  return { doc: { getElementById: (id) => els[id] }, els, loc: { href: `https://example.test/try/repo.html${search}`, search } };
}

// #9228: the chart runs Python in the tab for seconds (30 or more with developer tools open). The
// page said "Downloading" through all of it, so a finished download looked like a hung one.
test("the repository page says it is charting, not downloading, once the files are in", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const { doc, els, loc } = fakePage("?repo=o/app");
  const root = () => els["overview-root"].innerHTML;
  const seen = [];
  const fetchFn = fakeGitHub([blob("app.py"), blob("b.py")], { files: { "app.py": "X = 1\n", "b.py": "Y = 2\n" } });
  const watched = async (url, opts) => {
    seen.push(root());
    return fetchFn(url, opts);
  };
  let charting = false;
  const client = { warmup: async () => ({ ready: true }), chart: () => ((charting = true), new Promise(() => {})) };
  mountRepoApp(doc, client, watched, loc, null);
  while (!charting) await new Promise((r) => setImmediate(r));
  assert.ok(seen.some((html) => /Downloading o\/app from GitHub into this tab: 0 of 2 files/.test(html)), seen.join("\n"));
  assert.match(root(), /Downloaded 2 files\. Charting them in this tab… 0 s/);
  assert.doesNotMatch(root(), /Downloading/);
  t.mock.timers.tick(3000);
  assert.match(root(), /Charting them in this tab… 3 s/, "the wait keeps counting, so it never looks stuck");
});

test("a bad name typed while a repository charts stays on the page", async (t) => {
  t.mock.timers.enable({ apis: ["setInterval", "Date"] });
  const { doc, els, loc } = fakePage("?repo=o/app");
  let submit = null;
  els["repo-form"].addEventListener = (type, fn) => (submit = fn);
  const fetchFn = fakeGitHub([blob("app.py")], { files: { "app.py": "X = 1\n" } });
  let charting = false;
  const client = { warmup: async () => ({ ready: true }), chart: () => ((charting = true), new Promise(() => {})) };
  mountRepoApp(doc, client, fetchFn, loc, null);
  while (!charting) await new Promise((r) => setImmediate(r));
  els["repo-input"].value = "not a repo";
  submit({ preventDefault() {} });
  t.mock.timers.tick(2000);
  assert.match(els["overview-root"].innerHTML, /not a GitHub repository name/);
});
