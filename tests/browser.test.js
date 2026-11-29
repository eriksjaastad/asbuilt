// Tests for the browser-only static folder-charting page:
// 1. Unit tests for `collectProjectFiles` (path stripping, skipping `node_modules`/`.git`/`tests`
//    before `arrayBuffer()`, and reporting oversized >512 KB source files instead of hiding them).
// 2. Real headless Chromium test serving the static site, switching the browser context completely
//    OFFLINE (`context.setOffline(true)`), picking a folder with private sentinel code, charting it,
//    opening the five teaching questions, running Explain and Teach-Back, and proving ZERO network
//    requests carry project content or leave the page.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import http from "node:http";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { extname, join } from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";
import { MAX_FILE_BYTES, collectProjectFiles } from "../src/meet_your_code/page/browser.js";

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".wasm": "application/wasm",
};

function fakeFile(webkitRelativePath, content, sizeOverride = undefined) {
  const bytes = new TextEncoder().encode(content);
  return {
    name: webkitRelativePath.split("/").pop(),
    webkitRelativePath,
    size: sizeOverride ?? bytes.byteLength,
    async arrayBuffer() {
      return bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
    },
  };
}

function uncalledFile(webkitRelativePath) {
  return {
    name: webkitRelativePath.split("/").pop(),
    webkitRelativePath,
    size: 999_999,
    async arrayBuffer() {
      throw new Error(`arrayBuffer() must never be called on skipped file ${webkitRelativePath}`);
    },
  };
}

test("collectProjectFiles strips the root folder, never reads skipped/dot folders, and names >512 KB source files", async () => {
  const collected = await collectProjectFiles([
    fakeFile("my-secret-app/pyproject.toml", '[project]\nname = "my-secret-app"\n'),
    fakeFile("my-secret-app/src/app.py", "def run():\n    return 1\n"),
    fakeFile("my-secret-app/DECISIONS.md", "## D-001 Keep local\nLocal only.\n"),
    fakeFile("my-secret-app/demo.mp4", "binary video ignored"),
    fakeFile("my-secret-app/huge.py", "x = 1\n", MAX_FILE_BYTES + 10),
    uncalledFile("my-secret-app/node_modules/pkg/index.js"),
    uncalledFile("my-secret-app/.git/config"),
    uncalledFile("my-secret-app/sub/tests/test_app.py"),
    uncalledFile("my-secret-app/.venv/lib/site.py"),
  ]);

  assert.equal(collected.folderName, "my-secret-app");
  assert.deepEqual(
    collected.files.map((f) => f.path),
    ["pyproject.toml", "src/app.py", "DECISIONS.md"]
  );
  assert.deepEqual(collected.skippedDirs, ["node_modules", "sub/tests"]);
  assert.deepEqual(collected.unreadFiles, ["huge.py: larger than 512 KB, so not read in the browser"]);
  assert.equal(collected.hasGit, true, ".git is never read, but its presence is passed on");

  // Choosing a folder whose own name is in SKIPPED_DIRS (e.g. `test` or `build`) or starts with dots
  // falls back to `"project"` so `built.python_dir_links` never rejects the root folder itself.
  const skippedRoot = await collectProjectFiles([fakeFile("test/app.py", "def run():\n    return 1\n")]);
  assert.equal(skippedRoot.folderName, "project");
  const dottedRoot = await collectProjectFiles([fakeFile(".../app.py", "def run():\n    return 1\n")]);
  assert.equal(dottedRoot.folderName, "project");
});

test("collectProjectFiles sends folders only JavaScript skips, so Python files there are still charted", async () => {
  const collected = await collectProjectFiles([
    fakeFile("app/main.py", "import helpers\n"),
    fakeFile("app/vendor/helpers.py", "def h():\n    return 1\n"),
    fakeFile("app/test/fixtures.py", "X = 1\n"),
    fakeFile("app/coverage/report.py", "Y = 2\n"),
  ]);
  assert.deepEqual(
    collected.files.map((f) => f.path).sort(),
    ["coverage/report.py", "main.py", "test/fixtures.py", "vendor/helpers.py"]
  );
  assert.deepEqual(collected.skippedDirs, []);
  assert.equal(collected.hasGit, false);
});

test("static browser-only page charts a picked folder with internet off and sends zero network requests with project content", { timeout: 60_000 }, async () => {
  const root = mkdtempSync(join(tmpdir(), "asbuilt-browser-site-"));
  const siteDir = join(root, "site");
  const sampleProjectDir = join(root, "private-vibe-app");
  const SENTINEL = "ULTRA_PRIVATE_CODE_SENTINEL_88412";

  // Build `index.html`, `overview.js`, `browser.js`, `browser_worker.js`, and `meet_your_code_src.json` via Python.
  execFileSync(
    "uv",
    [
      "run",
      "--frozen",
      "--offline",
      "python",
      "-c",
      `from pathlib import Path; from meet_your_code.browser import write_app_files; write_app_files(Path(${JSON.stringify(siteDir)}))`,
    ],
    { timeout: 30_000 }
  );

  // Provide local offline ES-module stubs in `site/runtime/` so the real `browser_worker.js` Web Worker
  // boots in offline CI/worktree runs without needing 12 MB of external WASM wheels in git, while still
  // exercising the real `index.html` CSP, `browser.js` folder picker, Web Worker protocol, and `overview.js` UI.
  mkdirSync(join(siteDir, "runtime"), { recursive: true });
  writeFileSync(
    join(siteDir, "runtime", "tree-sitter.js"),
    `export class Language { static async load() { return {}; } }
export class Parser { static async init() {} setLanguage() {} parse() { return { rootNode: { id: 1, type: "program", isNamed: true, hasError: false, startIndex: 0, endIndex: 0, startPosition: { row: 0, column: 0 }, endPosition: { row: 0, column: 0 }, childCount: 0 }, delete() {} }; } delete() {} }
`
  );
  writeFileSync(
    join(siteDir, "runtime", "pyodide.mjs"),
    `export async function loadPyodide() {
  const dirs = new Set(["/"]);
  const files = new Map();
  let latestTeach = null;
  const FS = {
    analyzePath(p) { return { exists: dirs.has(p) || files.has(p) }; },
    mkdir(p) { dirs.add(p); },
    writeFile(p, bytes) { files.set(p, new TextDecoder().decode(bytes)); },
  };
  return {
    FS,
    async loadPackage() {},
    async runPythonAsync() {},
    globals: {
      get(name) {
        if (name === "_run_chart") {
          return (runDir, unreadJson) => {
            const unread = JSON.parse(unreadJson);
            const prefix = runDir + "/";
            const projectFiles = [...files.entries()].filter(([k]) => k.startsWith(prefix));
            const appSource = projectFiles.find(([k]) => k.endsWith("auth.py"))?.[1] || "";
            const hasSentinel = appSource.includes(${JSON.stringify(SENTINEL)});
            const skipped = [...dirs].filter((d) => d.startsWith(prefix) && !d.slice(prefix.length).includes("/")).map((d) => d.slice(prefix.length)).filter((d) => d === "node_modules" || d === "tests");
            const boxId = "auth.py:login_user:4";
            const overview = {
              project: "private-vibe-app",
              packages: [{ name: "flask", spec: ">=3.0", registry: "pypi", url: "https://pypi.org/project/flask/", dev: false, tags: [], summary: "" }],
              packages_unreadable: [],
              packages_read: ["pyproject.toml"],
              packages_not_read: [],
              components: {
                groups: [{ kind: "web pages", components: ["web app app in auth.py"] }],
                components: [{ name: "web app app in auth.py", kind: "web pages", ways_in: ["POST '/login' on app in auth.py: login_user()"], roots: [boxId], members: [{ id: boxId, name: "login_user()", why: "entry point" }] }],
                shared: [],
                no_path_found: [],
                arrows: [],
                entries_reaching_nothing: [],
                not_proven: [],
                files_not_read: [],
              },
              js_components: null,
              js_error: null,
              files: [{ id: "auth.py", boxes: [boxId] }],
              boxes: {
                [boxId]: {
                  id: boxId,
                  file: "auth.py",
                  name: "login_user()",
                  lines: [4, 7],
                  plain: ["Reads AUTH_TOKEN_SECRET from the environment."],
                  proven: hasSentinel ? "Sentinel verified locally in Worker MEMFS." : null,
                  badges: ["env"],
                  security: [{ fact: { kind: "env", how: "read", name: "AUTH_TOKEN_SECRET" }, plain: "This reads AUTH_TOKEN_SECRET from the environment.", expert: "os.environ['AUTH_TOKEN_SECRET'] reads AUTH_TOKEN_SECRET." }],
                  text: appSource,
                  rest: null,
                  calls: [],
                },
              },
              not_read: unread,
              skipped,
            };
            latestTeach = {
              project: "private-vibe-app",
              modes: { vibe: "Vibe", pro: "Pro" },
              questions: [
                { id: "secrets", question: "Where do the secrets and configuration settings live?", concept: "Env vars keep keys out of source files.", vibe_summary: "Reads AUTH_TOKEN_SECRET in login_user().", pro_summary: "1 env read: AUTH_TOKEN_SECRET in auth.py:4-7.", box_ids: [boxId], named_keys: ["AUTH_TOKEN_SECRET"], items: [] },
                { id: "network_failures", question: "What happens when an external network call or command fails?", concept: "Try blocks catch errors.", vibe_summary: "No outbound calls.", pro_summary: "0 outbound calls.", box_ids: [], items: [] },
                { id: "data_and_writes", question: "Where does input enter, and where does the program write files or call AI models?", concept: "Follow entry points.", vibe_summary: "1 web page entry.", pro_summary: "1 entry.", box_ids: [boxId] },
                { id: "libraries", question: "Which libraries does this project use, and what are they for?", concept: "Packages.", vibe_summary: "1 runtime library (flask).", pro_summary: "1 runtime.", box_ids: [], items: [] },
                { id: "architecture", question: "How is this project organized, and is there any code nothing reaches?", concept: "Components.", vibe_summary: "1 component.", pro_summary: "1 component.", box_ids: [boxId] },
              ],
              problems: [],
              box_ids: [boxId],
            };
            return JSON.stringify({ overview, teach: latestTeach });
          };
        }
        return (bodyJson) => {
          const req = JSON.parse(bodyJson);
          if (req.action === "teach_back") {
            return JSON.stringify({
              question_id: req.question_id,
              source: "curriculum",
              verdict: "not_checked",
              coach_reply: "Meet Your Code offline cannot judge free-form wording; compare against AUTH_TOKEN_SECRET.",
              named_facts: ["Reads AUTH_TOKEN_SECRET"],
              other_facts: [],
              box_ids: ["auth.py:login_user:4"],
            });
          }
          return JSON.stringify({
            question_id: req.question_id,
            style: req.style || "analogy",
            source: "curriculum",
            lesson: "Like a locked key cabinet on the studio wall: login_user() reads AUTH_TOKEN_SECRET from the environment.",
            analogy: "A key hook on the studio wall.",
            check_question: "Where does login_user() read AUTH_TOKEN_SECRET from?",
            box_ids: ["auth.py:login_user:4"],
          });
        };
      },
    },
  };
}
`
  );

  // Create a local user project folder containing private sentinel code + skipped node_modules.
  mkdirSync(join(sampleProjectDir, "node_modules", "leftpad"), { recursive: true });
  writeFileSync(join(sampleProjectDir, "pyproject.toml"), '[project]\nname = "private-vibe-app"\ndependencies = ["flask>=3.0"]\n');
  writeFileSync(
    join(sampleProjectDir, "auth.py"),
    `import os\nSECRET_MARKER = "${SENTINEL}"\n\ndef login_user():\n    return os.environ["AUTH_TOKEN_SECRET"]\n`
  );
  writeFileSync(join(sampleProjectDir, "node_modules", "leftpad", "index.js"), "module.exports = 1;\n");

  // Dumb static-only file server: refuses POST/PUT and only serves static GET files under `siteDir`.
  const serverRequests = [];
  const server = http.createServer((req, res) => {
    serverRequests.push({ method: req.method, url: req.url });
    if (req.method !== "GET") {
      res.writeHead(405);
      res.end("Static host only");
      return;
    }
    const cleanUrl = req.url === "/" ? "/index.html" : req.url.split("?")[0];
    const filePath = join(siteDir, cleanUrl);
    if (!filePath.startsWith(siteDir)) {
      res.writeHead(403);
      res.end();
      return;
    }
    try {
      const body = readFileSync(filePath);
      res.writeHead(200, { "Content-Type": MIME[extname(filePath)] || "application/octet-stream" });
      res.end(body);
    } catch {
      res.writeHead(404);
      res.end("Not found");
    }
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const port = server.address().port;

  let browser;
  try {
    browser = await chromium.launch({ headless: true });
    const context = await browser.newContext();
    const page = await context.newPage();
    const pageErrors = [];
    const allRequests = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("request", (req) => {
      allRequests.push({
        method: req.method(),
        url: req.url(),
        postData: req.postData() || "",
      });
    });

    await page.goto(`http://127.0.0.1:${port}/`);
    await page.getByText("Ready. You can turn Wi-Fi off now.").waitFor();

    // Disconnect the browser from the network BEFORE the user ever picks their project folder!
    await context.setOffline(true);
    const reqCountBeforePick = allRequests.length;

    await page.locator("#folder-input").setInputFiles(sampleProjectDir);
    await page.getByText("Questions you'll be asked").waitFor();
    await page.getByText("Where do the secrets and configuration settings live?").click();
    await page.getByText("Reads AUTH_TOKEN_SECRET in login_user().").waitFor();

    // Run "Explain this" and "Check my explanation" while completely offline!
    await page.locator('[data-action="explain"]').click();
    await page.getByText(/locked key cabinet/).waitFor();

    await page.locator('[name="teach_back"]').fill("login_user reads AUTH_TOKEN_SECRET from os.environ");
    await page.locator('[data-action="teach-back"]').click();
    await page.getByText(/AUTH_TOKEN_SECRET/).first().waitFor();

    // Assert zero network requests occurred from the moment the folder was picked onward!
    assert.equal(allRequests.length, reqCountBeforePick, "zero network requests may fire when picking or charting a folder");

    // Assert NO request from page boot onward ever went outside 127.0.0.1, used POST, or carried project content/filenames!
    for (const req of allRequests) {
      assert.equal(req.method, "GET", `unexpected ${req.method} ${req.url}`);
      assert.ok(req.url.startsWith(`http://127.0.0.1:${port}/`), `external request forbidden: ${req.url}`);
      assert.ok(!req.url.includes("private-vibe-app"), `folder name leaked in URL: ${req.url}`);
      assert.ok(!req.url.includes("auth.py"), `filename leaked in URL: ${req.url}`);
      assert.ok(!req.url.includes(SENTINEL), "sentinel leaked in URL");
      assert.ok(!req.postData.includes(SENTINEL), "sentinel leaked in body");
    }
    assert.deepEqual(pageErrors, []);
  } finally {
    await browser?.close();
    server.close();
    rmSync(root, { recursive: true, force: true });
  }
});
