// Browser-only entry point for Meet Your Code: reads a locally picked folder inside the tab, skips
// dependency/test/hidden trees before reading bytes, sends only in-memory bytes to the local
// Web Worker, and mounts overview.js's interactive component and teaching view.

import { createApp, esc } from "./overview.js";

// A browser tab has far less memory than a computer: a minified bundle above this crashed the tab.
export const MAX_FILE_BYTES = 512 * 1024;
export const READY = "Ready. You can turn Wi-Fi off now.";
export const READY_LOST = "The reader stopped. Reload the page with Wi-Fi on to start it again.";

// Exactly the folders the CLI skips for every language (`built._SKIP_DIRS`; tests/test_browser.py
// checks the copy). Folders only JavaScript skips (test, vendor, coverage) are still sent, because the
// Python side charts them; the JavaScript parser skips them itself and the page lists them as skipped.
export const SKIPPED_DIRS = new Set([
  "__pycache__",
  "__tests__",
  "build",
  "dist",
  "env",
  "node_modules",
  "site-packages",
  "tests",
  "venv",
]);

// Folders only the JavaScript parser skips (`javascript.SKIP`); a root folder with one of these names
// is renamed so the parser does not skip the whole project.
const JS_ONLY_SKIPPED = new Set(["test", "vendor", "coverage"]);

export const CHARTED_EXTENSIONS = new Set([
  ".py",
  ".js",
  ".jsx",
  ".ts",
  ".tsx",
  ".mjs",
  ".cjs",
  ".mts",
  ".cts",
]);

export const CHARTED_FILENAMES = new Set([
  "pyproject.toml",
  "requirements.txt",
  "package.json",
  "tsconfig.json",
  "jsconfig.json",
  "DECISIONS.md",
  "decisions.md",
]);

function extOf(name) {
  const dot = name.lastIndexOf(".");
  return dot >= 0 ? name.slice(dot).toLowerCase() : "";
}

function isChartedFile(baseName) {
  return CHARTED_FILENAMES.has(baseName) || CHARTED_EXTENSIONS.has(extOf(baseName));
}

export function safeFolderName(raw) {
  const cleaned = String(raw || "")
    .trim()
    .replace(/[^A-Za-z0-9._-]/g, "-")
    .replace(/^[.-]+/, "");
  const lower = cleaned.toLowerCase();
  if (!cleaned || SKIPPED_DIRS.has(lower) || JS_ONLY_SKIPPED.has(lower)) {
    return "project";
  }
  return cleaned;
}

/**
 * Whether the browser reads the file at `parts` (path segments under the project root), and the
 * skipped folder to report when a skipped folder is why not. One rule for picked folders and
 * GitHub repositories alike, matching the command line's skips.
 */
export function pathVerdict(parts) {
  const dirParts = parts.slice(0, -1);
  const baseName = parts[parts.length - 1];
  for (let i = 0; i < dirParts.length; i++) {
    const seg = dirParts[i];
    if (seg.startsWith(".")) return { read: false, skippedDir: null };
    if (SKIPPED_DIRS.has(seg)) return { read: false, skippedDir: dirParts.slice(0, i + 1).join("/") };
  }
  if (baseName.startsWith(".")) return { read: false, skippedDir: null };
  return { read: isChartedFile(baseName), skippedDir: null };
}

export const tooBig = (relPath) => `${relPath}: larger than 512 KB, so not read in the browser`;

/**
 * Filter a browser FileList/Array of File objects into `{ folderName, files, skippedDirs, unreadFiles }`.
 * Dependency, test, and hidden directories are skipped BEFORE calling `file.arrayBuffer()`, so large
 * `node_modules` or `.git` folders are never read into memory.
 */
export async function collectProjectFiles(fileList) {
  const rawItems = Array.from(fileList || []);
  const normalized = [];
  for (const file of rawItems) {
    const rawPath = String(file?.webkitRelativePath || file?.name || "").replace(/\\/g, "/").replace(/^\/+/, "");
    if (!rawPath) continue;
    const parts = rawPath.split("/").filter(Boolean);
    if (!parts.length || parts.includes(".") || parts.includes("..")) continue;
    normalized.push({ file, parts });
  }

  // Strip a single shared root folder name when webkitdirectory prefixes every file with it.
  let folderName = "project";
  if (normalized.length > 0 && normalized.every((item) => item.parts.length >= 2)) {
    const first = normalized[0].parts[0];
    if (normalized.every((item) => item.parts[0] === first)) {
      folderName = safeFolderName(first);
      for (const item of normalized) {
        item.parts = item.parts.slice(1);
      }
    }
  }

  const skippedDirs = new Set();
  const unreadFiles = [];
  const files = [];
  // `.git` itself is never read (no history, no remote URLs or tokens); only its presence is passed on,
  // so the page says the history was not read instead of saying there is none.
  let hasGit = false;

  for (const { file, parts } of normalized) {
    const dirParts = parts.slice(0, -1);
    if (dirParts[0] === ".git" || (parts.length === 1 && parts[0] === ".git")) hasGit = true;
    const verdict = pathVerdict(parts);
    if (verdict.skippedDir) skippedDirs.add(verdict.skippedDir);
    if (!verdict.read) continue;

    const relPath = parts.join("/");
    const size = typeof file.size === "number" ? file.size : 0;
    if (size > MAX_FILE_BYTES) {
      unreadFiles.push(tooBig(relPath));
      continue;
    }
    try {
      const buf = await file.arrayBuffer();
      if (buf.byteLength > MAX_FILE_BYTES) {
        unreadFiles.push(tooBig(relPath));
        continue;
      }
      files.push({ path: relPath, bytes: new Uint8Array(buf) });
    } catch (err) {
      unreadFiles.push(`${relPath}: could not read file (${String(err?.message || err)})`);
    }
  }

  return {
    folderName,
    files,
    skippedDirs: [...skippedDirs].sort(),
    unreadFiles,
    hasGit,
  };
}

/** Wrap a Web Worker instance with promise-based `chart(collected)` and `askTeacher(body)` calls. */
export function createWorkerClient(
  makeWorker = () => new Worker(new URL("./browser_worker.js", import.meta.url), { type: "module" }),
  onCrash = () => {},
) {
  let worker = null;
  let nextId = 1;
  const pending = new Map();

  function failAll(reason) {
    for (const [, slot] of pending) {
      slot.reject(new Error(reason));
    }
    pending.clear();
  }

  function ensureWorker() {
    if (worker) return worker;
    worker = makeWorker();
    worker.onmessage = (event) => {
      const msg = event?.data || {};
      const slot = pending.get(msg.id);
      if (!slot) return;
      pending.delete(msg.id);
      if (msg.ok) slot.resolve(msg.result);
      else slot.reject(new Error(msg.error || "Browser worker failed"));
    };
    worker.onerror = (event) => {
      const dead = worker;
      worker = null;
      dead?.terminate?.();
      failAll(event?.message || "Browser parser worker crashed (for example, stack limit exceeded)");
      onCrash();
    };
    return worker;
  }

  function call(type, payload) {
    const w = ensureWorker();
    const id = nextId++;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      w.postMessage({ id, type, ...payload });
    });
  }

  return {
    warmup() {
      return call("warmup", {});
    },
    chart(collected) {
      return call("chart", { project: collected });
    },
    async askTeacher(body) {
      try {
        return await call("teacher", { body });
      } catch (err) {
        return { error: String(err?.message || err) };
      }
    },
  };
}

/** Wire the folder picker button and `<input webkitdirectory>` to the Worker and `overview.js`. */
export function mountBrowserApp(doc = document, client = null) {
  const button = doc.getElementById("pick-folder");
  const input = doc.getElementById("folder-input");
  const statusEl = doc.getElementById("runtime-status");
  // A crashed worker loses the loaded parser; starting a new one downloads it again.
  client ??= createWorkerClient(undefined, () => {
    if (statusEl) statusEl.textContent = READY_LOST;
  });
  const overviewRoot = doc.getElementById("overview-root");
  if (!button || !input || !overviewRoot) return;

  let activeRun = 0;

  if (typeof client.warmup === "function") {
    client
      .warmup()
      .then(() => {
        if (statusEl) statusEl.textContent = READY;
      })
      .catch((err) => {
        if (statusEl) statusEl.textContent = `Local parser failed to load: ${String(err?.message || err)}`;
      });
  }

  button.addEventListener("click", () => {
    input.value = "";
    input.click();
  });

  input.addEventListener("change", async () => {
    if (!input.files || input.files.length === 0) return;
    const runId = ++activeRun;
    button.disabled = true;
    overviewRoot.innerHTML = `<p class="ov-empty" role="status">Reading your project in this browser tab. A big project can take a minute.</p>`;
    try {
      const collected = await collectProjectFiles(input.files);
      if (runId !== activeRun) return;
      if (collected.files.length === 0) {
        const why = collected.unreadFiles.length
          ? `Could not chart folder: ${esc(collected.unreadFiles.join("; "))}`
          : "No Python or JavaScript/TypeScript source files were found in the chosen folder.";
        overviewRoot.innerHTML = `<div class="ov-error" role="alert">${why}</div>`;
        return;
      }
      const { overview, teach } = await client.chart(collected);
      if (runId !== activeRun) return;
      createApp(overviewRoot, overview, teach, (body) => client.askTeacher(body));
    } catch (err) {
      if (runId !== activeRun) return;
      overviewRoot.innerHTML = `<div class="ov-error" role="alert">Could not chart folder: ${esc(err?.message || err)}</div>`;
    } finally {
      if (runId === activeRun) {
        button.disabled = false;
      }
    }
  });
}

if (typeof document !== "undefined" && document.getElementById("pick-folder")) {
  mountBrowserApp(document);
}
