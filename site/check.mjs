// Serve a built site the way site/vercel.json tells Vercel to, then load every page in Chromium (#9268).
// Usage: node site/check.mjs BUILT_SITE PROJECT_FOLDER SHOTS_DIR
// Fails on any CSP violation, page error or sideways scroll (blog pages too, once a post exists);
// charts PROJECT_FOLDER offline on /try/ and psf/requests on /try/repo.html; saves desktop and phone
// screenshots of each page into SHOTS_DIR.
import http from "node:http";
import { existsSync, mkdirSync, readFileSync, statSync } from "node:fs";
import { extname, join } from "node:path";
import { chromium } from "playwright-core";
import { READY } from "../src/meet_your_code/page/browser.js";

const [site, project, shots] = process.argv.slice(2);
mkdirSync(shots, { recursive: true });
const config = JSON.parse(readFileSync(join(site, "vercel.json"), "utf8"));
const MIME = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8", ".wasm": "application/wasm", ".zip": "application/zip", ".whl": "application/zip",
  ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain; charset=utf-8", ".xml": "application/xml" };

// Every matching rule applies; vercel.json keeps each header key in exactly one matching rule.
function headersFor(path) {
  const out = {};
  for (const rule of config.headers) {
    if (new RegExp(`^${rule.source}$`).test(path)) for (const h of rule.headers) out[h.key] = h.value;
  }
  return out;
}

const server = http.createServer((req, res) => {
  const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
  let file = join(site, path);
  if (existsSync(file) && statSync(file).isDirectory()) file = join(file, "index.html");
  if (!existsSync(file)) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { "Content-Type": MIME[extname(file)] || "application/octet-stream", ...headersFor(path) });
  res.end(readFileSync(file));
});
await new Promise((ok) => server.listen(0, "127.0.0.1", ok));
const origin = `http://127.0.0.1:${server.address().port}`;
const browser = await chromium.launch({ headless: true, args: ["--use-mock-keychain"] });
const problems = [];

async function open(url, viewport, name) {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  page.on("console", (m) => { if (/Content.Security.Policy|Refused/i.test(m.text())) problems.push(`${name}: ${m.text()}`); });
  page.on("pageerror", (e) => problems.push(`${name}: ${e.message}`));
  await page.goto(url);
  return { context, page };
}

try {
  for (const [w, h, tag] of [[1440, 900, "desktop"], [375, 812, "phone"]]) {
    const blog = existsSync(join(site, "blog", "index.html"))  // built only once a post exists (site/blog.py)
      ? [["/blog/", "blog"], [new URL(readFileSync(join(site, "blog", "feed.xml"), "utf8").match(/<link>([^<]+\/blog\/[^<]+)<\/link>/)[1]).pathname, "post"]]
      : [];
    for (const [path, name] of [["/", "landing"], ["/privacy/", "privacy"], ...blog]) {
      const { context, page } = await open(origin + path, { width: w, height: h }, name);
      await page.waitForLoadState("networkidle");
      const scrollW = await page.evaluate(() => document.documentElement.scrollWidth);
      if (scrollW > w) problems.push(`${name} ${tag}: scrolls sideways (${scrollW}px)`);
      await page.screenshot({ path: join(shots, `${name}-${tag}.png`), fullPage: true });
      await context.close();
    }

    const { context, page } = await open(`${origin}/try/`, { width: w, height: h }, "try");
    await page.getByText(READY).waitFor({ timeout: 120_000 });
    await context.setOffline(true);
    await page.setInputFiles("#folder-input", project);
    await page.locator('[data-action="select-question"]').first().waitFor({ timeout: 120_000 });
    await page.screenshot({ path: join(shots, `try-${tag}.png`) });
    if (tag === "desktop") {
      await page.locator('[data-action="select-question"]', { hasText: "external network call" }).first().click();
      await page.mouse.move(0, 0);
      await page.waitForTimeout(500);
      await page.setViewportSize({ width: 1280, height: 900 });
      await page.screenshot({ path: join(shots, "teach.png") });
    }
    await context.close();

    const repo = await open(`${origin}/try/repo.html?repo=psf/requests`, { width: w, height: h }, "repo");
    await repo.page.locator('[data-action="select-question"]').first().waitFor({ timeout: 180_000 });
    await repo.page.screenshot({ path: join(shots, `repo-${tag}.png`) });
    await repo.context.close();
  }
} finally {
  await browser.close();
  server.close();
}
if (problems.length) { console.error(problems.join("\n")); process.exit(1); }
console.log(`site/check.mjs: every page loaded under its CSP; screenshots in ${shots}`);
