// The browser page with the REAL runtime (Pyodide + web-tree-sitter), not stubs: it must chart a
// project exactly as the command line does (D-002), with Wi-Fi off and no request leaving the tab.
//
// The runtime is about 16 MB, so this test needs it on disk: set MEET_YOUR_CODE_BROWSER_RUNTIME to a folder
// holding the files `python -m meet_your_code.browser` downloads (for example dist/browser-site/runtime).
// Without it the test is skipped and says so; a skip is not a pass.

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import http from "node:http";
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { extname, join } from "node:path";
import test from "node:test";
import { chromium } from "playwright-core";
import { READY } from "../src/meet_your_code/page/browser.js";

// ASBUILT_BROWSER_RUNTIME is the name before the rename (D-029), still read when the new one is unset.
const RUNTIME = process.env.MEET_YOUR_CODE_BROWSER_RUNTIME ?? process.env.ASBUILT_BROWSER_RUNTIME;
const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".wasm": "application/wasm",
  ".zip": "application/zip",
  ".whl": "application/zip",
};

function write(root, rel, text) {
  const full = join(root, rel);
  mkdirSync(full.slice(0, full.lastIndexOf("/")), { recursive: true });
  writeFileSync(full, text);
}

function bundle(functions) {
  return "var é=1;" + Array.from({ length: functions }, (_, i) => `function f${i}(a){return a+${i}}`).join(";") + "\n";
}

function sampleProject(root) {
  write(root, "pyproject.toml", '[project]\nname = "demo"\ndependencies = ["requests>=2"]\n');
  write(root, "demo/__init__.py", "");
  write(root, "demo/__main__.py", "from demo.app import run\n\nrun()\n");
  write(
    root,
    "demo/app.py",
    'import os\nimport subprocess\n\nfrom demo.vendor.helpers import tidy\n\n\ndef run():\n    """Read the key and call out."""\n' +
      '    key = os.environ.get("DEMO_KEY", "")\n    try:\n        subprocess.run(["echo", tidy(key)], check=True, timeout=5)\n' +
      "    except subprocess.CalledProcessError:\n        return None\n    return key\n",
  );
  write(root, "demo/vendor/__init__.py", "");
  write(root, "demo/vendor/helpers.py", "def tidy(text):\n    return text.strip()\n");
  // A second way in that shares the helper, so two components can be paired (#9296).
  write(root, "demo/tool.py", 'from demo.vendor.helpers import tidy\n\n\ndef main():\n    return tidy(" x ")\n\n\nif __name__ == "__main__":\n    main()\n');
  write(root, "package.json", '{"name": "web", "dependencies": {"react": "^18"}}\n');
  // Non-ASCII before and inside the code: byte columns must match the command line's.
  write(
    root,
    "web/main.js",
    '// café ☕ 🚀\nimport { greet } from "./greet.js";\nconst naïve = "naïve 🚀";\nexport async function load() {\n  const r = await fetch("/api/" + naïve);\n  return greet(await r.text());\n}\nload();\n',
  );
  write(root, "web/greet.js", "export function greet(name) {\n  return `héllo ${name}`;\n}\n");
  write(root, "web/view.tsx", "export function View({ who }: { who: string }) {\n  return <p>{who}</p>;\n}\n");
  // One long minified-style line with non-ASCII text: this took minutes before the column fix.
  write(root, "web/bundle.js", bundle(3000));
  write(root, ".git/HEAD", "ref: refs/heads/main\n");
}

function cliCharts(projectDir) {
  const code =
    "import json,sys\nfrom pathlib import Path\nfrom meet_your_code import overview, why, teach\n" +
    "root=Path(sys.argv[1]); p=overview.build(root)\n" +
    "w=why.build(root, file_ids=[f['id'] for f in p.get('files') or []])\n" +
    "print(json.dumps({'overview': p, 'teach': teach.from_overview(p, why_payload=w)}))\n";
  return JSON.parse(execFileSync("uv", ["run", "--frozen", "--offline", "python", "-c", code, projectDir], { maxBuffer: 1 << 28 }));
}

// Differences the browser is allowed to have, because it withholds and says so: the git history
// (no git in a tab) and package descriptions (installed packages are not read).
function comparable({ overview, teach }) {
  const o = structuredClone(overview);
  const t = structuredClone(teach);
  delete t.why;
  for (const pkg of o.packages || []) delete pkg.summary;
  t.questions = t.questions.filter((q) => q.id !== "libraries");
  return { overview: o, teach: t };
}

test("browser page with the real runtime charts exactly what the command line charts, offline", { skip: RUNTIME ? false : "set MEET_YOUR_CODE_BROWSER_RUNTIME to the runtime folder to run this test", timeout: 300_000 }, async () => {
  const root = mkdtempSync(join(tmpdir(), "myc-runtime-"));
  const site = join(root, "site");
  const project = join(root, "demo");
  sampleProject(project);
  execFileSync("uv", ["run", "--frozen", "--offline", "python", "-m", "meet_your_code.browser", site, "--runtime-dir", RUNTIME], { timeout: 120_000 });

  const server = http.createServer((req, res) => {
    const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
    try {
      const body = readFileSync(join(site, path === "/" ? "index.html" : path));
      res.writeHead(200, { "Content-Type": MIME[extname(path) || ".html"] || "application/octet-stream" });
      res.end(body);
    } catch {
      res.writeHead(404);
      res.end();
    }
  });
  await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch({ headless: true, args: ["--use-mock-keychain"] });
  try {
    const context = await browser.newContext();
    const page = await context.newPage();
    await page.goto(origin);
    await page.getByText(READY).waitFor({ timeout: 120_000 });

    const requests = [];
    context.on("request", (r) => requests.push(r.url()));
    await context.setOffline(true);
    const started = Date.now();
    await page.setInputFiles("#folder-input", project);
    await page.locator('[data-action="select-question"]').first().waitFor({ timeout: 120_000 }).catch(async (err) => {
      throw new Error(`${err.message}\npage said: ${(await page.textContent("#overview-root")).trim().slice(-300)}`);
    });
    const seconds = (Date.now() - started) / 1000;
    assert.deepEqual(requests, [], "nothing may be requested once the page is ready");
    assert.ok(seconds < 60, `charting took ${seconds}s`);

    // The same chart, through the page's own worker, as data.
    const charted = await page.evaluate(async () => {
      const m = await import("./browser.js");
      const input = document.getElementById("folder-input");
      return m.createWorkerClient().chart(await m.collectProjectFiles(input.files));
    }).catch((err) => ({ error: String(err) }));
    // A second worker needs the runtime again; reading it from the HTTP cache is allowed only online.
    if (charted.error) {
      await context.setOffline(false);
      Object.assign(charted, await page.evaluate(async () => {
        const m = await import("./browser.js");
        return m.createWorkerClient().chart(await m.collectProjectFiles(document.getElementById("folder-input").files));
      }));
      delete charted.error;
    }

    assert.deepEqual(comparable(charted), comparable(cliCharts(project)));
    const ids = charted.overview.files.map((f) => f.id);
    assert.ok(ids.includes("demo/vendor/helpers.py"), "a Python vendor/ folder is charted, as on the command line");
    assert.ok(ids.includes("web/main.js") && ids.includes("web/view.tsx"));
    // The notes beside the code (#8806) come from the same parse in the tab: none is lost on the way.
    const noted = (id) => charted.overview.boxes[id].notes.map((n) => `${n.line} ${n.name}`);
    assert.deepEqual(noted("demo/app.py:run:7"), ["10 try / except"]);
    assert.deepEqual(noted("web/main.js:load:4"), ["5 await", "6 await"]);
    // The reader's path: a component, its file, then the function's code with its notes beside it.
    await page.locator('[data-action="select-tab"]').first().click();
    await page.locator('[data-action="open-component"]').first().click();
    await page.locator('[data-action="open-file"][data-file="demo/app.py"]').click();
    await page.locator("details.ov-source summary", { hasText: "Source code with" }).first().click();
    const annotated = page.locator(".ov-annotated").first();
    await annotated.waitFor({ state: "visible" });
    assert.match(await annotated.textContent(), /10\s*try:.*Common pattern: try \/ except/s);
    const history = charted.teach.why.vibe_summary;
    assert.match(history, /could not read this project's git history/);
    assert.doesNotMatch(history, /No DECISIONS\.md file or git commit history was found/);

    // #9296: the worker builds a pair's lesson as the command line's teacher endpoint does.
    const comps = charted.teach.lessons.filter((l) => l.kind === "component" && l.language === "python").map((l) => l.name);
    assert.ok(comps.length >= 2, `the sample has two Python components to pair: ${comps}`);
    const pairId = `pair:python:${comps[0]}|python:${comps[1]}`;
    await context.setOffline(false);
    const paired = await page.evaluate(async (qid) => {
      const m = await import("./browser.js");
      const client = m.createWorkerClient();
      await client.chart(await m.collectProjectFiles(document.getElementById("folder-input").files));
      return client.askTeacher({ action: "pair", question_id: qid });
    }, pairId);
    assert.equal(paired.id, pairId, JSON.stringify(paired).slice(0, 300));
    assert.equal(paired.kind, "pair");
    assert.equal(paired.meet, "demo/vendor/helpers.py");

    // A file too big for a browser tab is left out and named; the rest still charts. (1.3 MB of
    // minified code crashed the tab before the 512 KB limit.)
    const big = join(root, "big");
    write(big, "small.js", "export function ok() {\n  return 1;\n}\n");
    write(big, "huge.js", bundle(40000));
    await context.setOffline(true);
    await page.setInputFiles("#folder-input", big);
    await page.getByText("huge.js: larger than 512 KB, so not read in the browser").first().waitFor({ timeout: 120_000 });
    assert.match(await page.textContent("#overview-root"), /1 file/);

    // The public-repository page, with GitHub stood in by routes serving the same sample project:
    // the share link alone charts it, only GitHub's two hosts are asked, and the chart matches.
    await context.setOffline(false);
    const { readdirSync, statSync } = await import("node:fs");
    const walk = (dir, pre = "") =>
      readdirSync(join(dir, pre)).flatMap((n) => {
        const rel = pre ? `${pre}/${n}` : n;
        return statSync(join(dir, rel)).isDirectory() ? walk(dir, rel) : [{ type: "blob", path: rel, size: statSync(join(dir, rel)).size }];
      });
    const hosts = new Set();
    const gh = await browser.newContext();
    await gh.route("https://api.github.com/**", (route) => {
      hosts.add("api.github.com");
      const url = route.request().url();
      const body = url.endsWith("/repos/someone/demo") ? { default_branch: "main" } : { tree: walk(project), truncated: false };
      route.fulfill({ status: 200, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(body) });
    });
    await gh.route("https://raw.githubusercontent.com/**", (route) => {
      hosts.add("raw.githubusercontent.com");
      const rel = decodeURIComponent(new URL(route.request().url()).pathname.split("/").slice(4).join("/"));
      route.fulfill({ status: 200, headers: { "Access-Control-Allow-Origin": "*" }, body: readFileSync(join(project, rel)) });
    });
    gh.on("request", (r) => {
      const host = new URL(r.url()).hostname;
      if (host !== "127.0.0.1") hosts.add(host);
    });
    // Everything the page says while it works, in order (#9228: it said "Downloading" while charting).
    await gh.addInitScript(() => {
      window.__said = [];
      new MutationObserver(() => {
        const text = document.getElementById("overview-root")?.textContent.trim() || "";
        if (text !== window.__said.at(-1)) window.__said.push(text);
      }).observe(document, { subtree: true, childList: true, characterData: true });
    });
    const repoPage = await gh.newPage();
    await repoPage.goto(`${origin}/repo.html?repo=someone/demo`);
    await repoPage.locator('[data-action="select-question"]').first().waitFor({ timeout: 120_000 });
    assert.deepEqual([...hosts].sort(), ["api.github.com", "raw.githubusercontent.com"]);
    const said = await repoPage.evaluate(() => window.__said);
    const charting = said.findIndex((s) => /^Downloaded \d+ files\. Charting them in this tab…/.test(s));
    assert.ok(charting > 0, said.join("\n"));
    assert.ok(said.slice(0, charting).some((s) => / \d+ of \d+ files…$/.test(s)), said.join("\n"));
    assert.ok(!said.slice(charting).some((s) => /Downloading/.test(s)), "once the files are in, it never says Downloading again");
    assert.match(await repoPage.textContent("#repo-share"), /repo\.html\?repo=someone\/demo/);
    // On a phone the Chart it button and the share link stay inside the form's box (they were cut off).
    await repoPage.setViewportSize({ width: 375, height: 800 });
    const bar = await repoPage.locator(".br-picker-bar").boundingBox();
    for (const sel of [".br-pick-btn", "#repo-share a"]) {
      const box = await repoPage.locator(sel).boundingBox();
      assert.ok(box.x + box.width <= bar.x + bar.width, `${sel} ends at ${box.x + box.width}, past the box at ${bar.x + bar.width}`);
    }
    await repoPage.setViewportSize({ width: 1280, height: 800 });
    // The questions, a component's lesson and the code with its notes all work from a repository too.
    await repoPage.locator('[data-action="select-tab"]').first().click();
    await repoPage.locator('[data-action="open-component"]').first().click();
    await repoPage.locator('[data-action="open-file"][data-file="demo/app.py"]').click();
    await repoPage.locator("details.ov-source summary", { hasText: "Source code with" }).first().click();
    assert.match(await repoPage.locator(".ov-annotated").first().textContent(), /10\s*try:.*Common pattern: try \/ except/s);
    await repoPage.goto(`${origin}/repo.html?repo=someone/demo`);
    await repoPage.locator('[data-action="select-question"]').first().click({ timeout: 120_000 });
    await repoPage.locator("[name=teach_back]").first().waitFor({ state: "visible" });
    const fromRepo = await repoPage.evaluate(async () => {
      const r = await import("./repo.js");
      const b = await import("./browser.js");
      return b.createWorkerClient().chart(await r.fetchRepo("someone/demo"));
    });
    const expected = comparable(cliCharts(project));
    const actual = comparable(fromRepo);
    // The folder is named after the repository here, and .git/HEAD is not in a GitHub tree.
    expected.overview.files = expected.overview.files.filter((f) => !f.id.startsWith(".git"));
    assert.deepEqual(actual.overview.files, expected.overview.files);
    assert.deepEqual(actual.overview.boxes, expected.overview.boxes);
    assert.deepEqual(actual.teach.questions, expected.teach.questions);
    assert.match(fromRepo.teach.why.vibe_summary, /could not read this project's git history/);
  } finally {
    await browser.close();
    server.close();
    rmSync(root, { recursive: true, force: true });
  }
});
